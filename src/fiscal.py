"""Fiscal da grade: confere o que já devia ter saído hoje e ainda não saiu.

O GitHub atrasa ou pula rodadas marcadas (em 23/12 o post das 8h10 e o destaque das 11h40 nem rodaram). Este arquivo tem
a grade do dia e um diário (state/grade.json) onde cada rodada anota "comecei", "feito" ou "falhou". O workflow fiscal.yml
acorda várias vezes por hora, compara os dois e dispara o que faltou.

Só usa a biblioteca padrão: roda em segundos, sem instalar nada.
  python src/fiscal.py            -> escreve "comando slot" do que está atrasado (ou nada)
  python src/fiscal.py --resumo   -> mostra a situação de cada horário de hoje
  python src/fiscal.py --espera   -> segundos até o próximo horário, se estiver perto
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRT = timezone(timedelta(hours=-3))
FOLGA_MIN = 15       # espera isto depois do horário antes de considerar atrasado
MAX_TENTATIVAS = 2   # por horário, por dia
ESPERA_VAZIO = 75    # rodou e não achou nada para postar: tenta de novo depois deste tempo
MAX_FILA = 3         # por post agendado, por dia

TODOS = range(7)     # 0 = segunda ... 6 = domingo
# slot, comando, horário (Brasília), até quando ainda faz sentido, dias
GRADE = [
    ("clima", "clima", "07:10", "12:30", TODOS),
    ("post_manha", "post", "08:10", "11:20", TODOS),
    ("hoje", "hoje", "09:40", "15:00", (5, 6)),
    ("destaque", "destaque", "11:40", "16:20", TODOS),
    ("post_tarde", "post", "17:20", "21:30", (0, 1, 2, 4, 5, 6)),
    ("agenda", "agenda", "17:20", "21:30", (3,)),
    ("reel", "reel", "19:30", "22:40", "reel_dias"),
    ("story", "story", "21:10", "23:20", (6, 0, 1, 2, 3)),
]
# cron do guizo.yml -> slot (o horário do cron diz qual era a tarefa, mesmo que a rodada chegue horas depois)
CRON = {
    "10 10 * * *": "clima", "10 11 * * *": "post_manha", "40 12 * * 0,6": "hoje", "40 14 * * *": "destaque",
    "20 20 * * 0,1,2,3,5,6": "post_tarde", "20 20 * * 4": "agenda", "30 22 * * *": "reel", "10 0 * * *": "story",
}


def _json(p, padrao):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return padrao


def _config(raiz):
    """Lê só o que o fiscal precisa do settings.yaml, sem depender do PyYAML."""
    try:
        s = (raiz / "config" / "settings.yaml").read_text(encoding="utf-8")
    except Exception:
        s = ""
    m = re.search(r"^reel_dias:\s*\[([^\]]*)\]", s, re.M)
    dias = tuple(int(x) for x in re.findall(r"\d", m.group(1))) if m else tuple(TODOS)
    a = re.search(r"^ativo:\s*(\w+)", s, re.M)
    return {"reel_dias": dias, "ativo": bool(a) and a.group(1).lower() == "true"}


def _hora(agora, hm):
    h, m = map(int, hm.split(":"))
    return agora.replace(hour=h, minute=m, second=0, microsecond=0)


def diario(raiz=ROOT, agora=None) -> dict:
    agora = agora or datetime.now(BRT)
    return _json(raiz / "state" / "grade.json", {}).get(agora.strftime("%Y-%m-%d"), {})


def anota(slot, situacao, raiz=ROOT, agora=None, motivo=""):
    """Grava no diário. 'inicio' conta uma tentativa. 'vazio' = rodou sem erro e nada foi publicado."""
    agora = agora or datetime.now(BRT)
    arq = raiz / "state" / "grade.json"
    tudo = _json(arq, {})
    dia = tudo.setdefault(agora.strftime("%Y-%m-%d"), {})
    r = dia.setdefault(slot, {"tentativas": 0})
    if situacao == "inicio":
        r["tentativas"] = r.get("tentativas", 0) + 1
    r["situacao"], r["hora"] = situacao, agora.strftime("%H:%M")
    r.pop("motivo", None)
    if motivo:
        r["motivo"] = motivo[:160]
    arq.parent.mkdir(exist_ok=True)
    arq.write_text(json.dumps(dict(sorted(tudo.items())[-14:]), ensure_ascii=False, indent=1), encoding="utf-8")


def slot_agora(cmd, cron="", agora=None):
    """Descobre de qual horário é esta rodada: pelo cron; numa rodada manual, pelo comando e pela hora."""
    if cron:
        return CRON.get(cron, "")
    agora = agora or datetime.now(BRT)
    cand = [g for g in GRADE if g[1] == cmd and _hora(agora, g[2]) - timedelta(hours=1) <= agora <= _hora(agora, g[3])]
    return cand[-1][0] if cand else ""


def vencido(slot, agora=None) -> bool:
    """Rodada que chegou tarde demais (ex.: o post da manhã às 13h)."""
    agora = agora or datetime.now(BRT)
    g = next((g for g in GRADE if g[0] == slot), None)
    if not g:
        return False
    # o cron das 21h10 que só chega depois da meia-noite cai no dia seguinte: também passou da hora
    return agora > _hora(agora, g[3]) + timedelta(minutes=30) or agora < _hora(agora, g[2]) - timedelta(hours=1)


def fila(raiz=ROOT) -> list:
    """Posts agendados: config/pronto.json e config/fila/*.json, do mais antigo para o mais novo."""
    out = []
    for f in [raiz / "config" / "pronto.json", *sorted((raiz / "config" / "fila").glob("*.json"))]:
        d = _json(f, None)
        if not isinstance(d, dict):
            continue
        q = d.get("publicar_em")
        if not q and f.parent.name == "fila":
            continue  # na fila a hora é obrigatória (sem hora = rascunho)
        try:
            quando = datetime.fromisoformat(q).replace(tzinfo=BRT) if q else datetime(2000, 1, 1, tzinfo=BRT)
        except (ValueError, TypeError):
            continue
        out.append((quando, f))
    return sorted(out, key=lambda x: (x[0], x[1].name))


def situacao(raiz=ROOT, agora=None) -> list:
    """[(slot, comando, estado)] de hoje."""
    agora = agora or datetime.now(BRT)
    cfg, dia = _config(raiz), diario(raiz, agora)
    fechado = _json(raiz / "state" / "feed_fechado.json", {}).get("dia") == agora.strftime("%Y-%m-%d")
    out = []
    for slot, cmd, ini, fim, dias in GRADE:
        dias = cfg["reel_dias"] if dias == "reel_dias" else dias
        if agora.weekday() not in dias:
            continue
        r = dia.get(slot, {})
        if r.get("situacao") == "feito":
            e = "feito"
        elif fechado and cmd in ("post", "agenda", "destaque"):
            e = "feed fechado"
        elif agora < _hora(agora, ini) + timedelta(minutes=FOLGA_MIN):
            e = "ainda não é hora"
        elif r.get("tentativas", 0) >= MAX_TENTATIVAS:
            e = "vazio" if r.get("situacao") == "vazio" else "desistiu"
        elif agora > _hora(agora, fim):
            e = "vazio" if r.get("situacao") == "vazio" else "perdido"
        elif r.get("situacao") == "vazio" and agora < _hora(agora, r["hora"]) + timedelta(minutes=ESPERA_VAZIO):
            e = "vazio"  # saiu sem nada agora há pouco: espera aparecer pauta nova
        else:
            e = "atrasado"
        out.append((slot, cmd, e))
    return out


def aviso_ha_pouco(raiz=ROOT, agora=None, minutos=60) -> bool:
    """Saiu aviso urgente há menos de 1 h? O post da fila espera, pra não empurrar o aviso pra baixo (30/12: dois de água em 14 min)."""
    agora = agora or datetime.now(BRT)
    h = _json(raiz / "state" / "history.json", [])
    if not isinstance(h, list) or not h or h[-1].get("tipo") != "ALERTA":
        return False
    try:
        q = datetime.strptime(str(h[-1].get("quando"))[:13], "%Y%m%d-%H%M").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return timedelta(0) <= agora - q < timedelta(minutes=minutos)


def comercial(d) -> bool:
    """Post que divulga um negócio (dica de casa, parceiro, publicidade, anúncio da própria página)."""
    return bool(d.get("comercial") or d.get("tipo") == "DICA" or "publicidade" in str(d.get("titulo", "")).lower()[:20])


def propaganda(raiz=ROOT, agora=None) -> tuple:
    """(comerciais nos últimos 3 posts do feed, comerciais nos últimos 7 dias). O dono não quer o perfil com cara de propaganda
    (31/12: no dia 30 saíram três seguidos). Post feito à mão no Instagram entra pelas métricas, se começar com "Publicidade"."""
    agora = agora or datetime.now(BRT)
    posts = []
    for h in _json(raiz / "state" / "history.json", []) or []:
        try:
            posts.append((datetime.strptime(str(h.get("quando"))[:13], "%Y%m%d-%H%M").replace(tzinfo=timezone.utc), comercial(h)))
        except (ValueError, AttributeError):
            continue
    for p in (_json(raiz / "state" / "metricas.json", {}).get("posts") or {}).values():
        if p.get("tipo") == "?" and comercial(p):
            try:
                posts.append((datetime.strptime(p["quando"], "%Y-%m-%d %H:%M").replace(tzinfo=BRT), True))
            except (ValueError, KeyError):
                continue
    posts = sorted(x for x in posts if x[0] <= agora)
    return sum(c for _, c in posts[-3:]), sum(c for q, c in posts if agora - q < timedelta(days=7))


def _perto_de_outro(d, raiz, agora, horas=2) -> bool:
    """Tem post de conteúdo do feed saído há menos de 2 h ou marcado para as próximas 2 h? O comercial atrasado espera
    (simulação de 31/12: o da Arena cairia 10 minutos antes do post da escola)."""
    perto = timedelta(hours=horas)
    for q, f in fila(raiz):
        o = _json(f, {})
        if o.get("publicar_em") and o.get("titulo") != d.get("titulo") and not o.get("so_story") and not comercial(o) and agora - perto < q <= agora + perto:
            return True
    h = _json(raiz / "state" / "history.json", [])
    try:
        u = datetime.strptime(str(h[-1].get("quando"))[:13], "%Y%m%d-%H%M").replace(tzinfo=timezone.utc)
    except (ValueError, IndexError, KeyError, AttributeError):
        return False
    return timedelta(0) <= agora - u < perto


def venceu(d, agora=None) -> bool:
    """O item da fila passou do dia? Vale o "valido_ate"; sem ele, story e post que diz "hoje" ou "amanhã" só servem no próprio
    dia (31/12: se o GitHub atrasasse, "Sem plano pra hoje?" sairia no dia 1º)."""
    hoje = (agora or datetime.now(BRT)).strftime("%Y-%m-%d")
    ate, dia = str(d.get("valido_ate") or ""), str(d.get("publicar_em") or "")[:10]
    if not ate and dia and (d.get("so_story") or re.search(r"\b(hoje|amanh[ãa])\b", f"{d.get('titulo', '')} {str(d.get('legenda', ''))[:160]}", re.I)):
        ate = dia
    return bool(ate) and ate < hoje


def segura_propaganda(d, raiz=ROOT, agora=None) -> bool:
    """Post comercial da fila espera a vez: 3 posts de conteúdo entre um e outro, no máximo 2 por semana, e só perto da hora marcada."""
    if venceu(d, agora):
        return True
    if not comercial(d) or d.get("comercial") == "fixo":  # "fixo" = tem data que não dá pra mudar
        return False
    agora = agora or datetime.now(BRT)
    perto, semana = propaganda(raiz, agora)
    if perto or semana >= 2 or str(d.get("valido_ate") or "9999") < agora.strftime("%Y-%m-%d"):
        return True
    if _perto_de_outro(d, raiz, agora):
        return True
    try:
        h = datetime.fromisoformat(d["publicar_em"]).replace(tzinfo=BRT)
    except (KeyError, ValueError, TypeError):
        return False
    ini = agora.replace(hour=h.hour, minute=h.minute, second=0, microsecond=0)
    return not ini <= agora <= ini + timedelta(hours=3)


def atrasado(raiz=ROOT, agora=None):
    """(comando, slot) do que precisa rodar agora, ou None. Um por vez: a próxima passada pega o seguinte."""
    agora = agora or datetime.now(BRT)
    if not _config(raiz)["ativo"] or agora.hour < 7 or (agora.hour == 23 and agora.minute >= 30):
        return None
    if _json(raiz / "state" / "acesso.json", {}).get("caiu"):  # sem token não adianta chamar post: só o plantão, que testa se voltou
        return ("plantao", "plantao") if falta_plantao(raiz, agora) == 0 else None
    dia = diario(raiz, agora)
    segura = aviso_ha_pouco(raiz, agora)
    for quando, f in fila(raiz):
        chave = f"fila:{f.stem}"
        if segura and not (_json(f, {}).get("so_story") or _json(f, {}).get("urgente")):
            continue
        if segura_propaganda(_json(f, {}), raiz, agora):
            continue
        if quando.year > 2000 and agora >= quando + timedelta(minutes=3) and dia.get(chave, {}).get("tentativas", 0) < MAX_FILA:
            return "pronto", chave
    devidos = [(s, c) for s, c, e in situacao(raiz, agora) if e == "atrasado"]
    if devidos:
        return devidos[0][1], devidos[0][0]
    return ("plantao", "plantao") if falta_plantao(raiz, agora) == 0 else None


PLANTAO_MIN = 40  # de quanto em quanto tempo o plantão tem de olhar as notícias (28/12: o GitHub deixou das 11h34 às 17h28 sem olhar)


def falta_plantao(raiz=ROOT, agora=None):
    """Minutos até a próxima olhada do plantão (0 = já devia ter olhado). None = fora do horário ou sem registro ainda."""
    agora = agora or datetime.now(BRT)
    if agora.hour < 7 or (agora.hour == 23 and agora.minute >= 25):
        return None
    st = _json(raiz / "state" / "plantao.json", {})
    if st and not st.get("ultima"):  # já rodou antes de existir o registro: está devendo
        return 0
    try:
        ultima = datetime.fromisoformat(max(st.get("ultima", ""), st.get("tentou", "")))
    except (ValueError, TypeError):
        return None
    return max(0, PLANTAO_MIN - (agora - ultima).total_seconds() / 60)


def espera(raiz=ROOT, agora=None, maximo=65) -> int:
    """Segundos até o próximo horário da grade ou da fila, se faltar no máximo `maximo` minutos; senão 0.
    O GitHub acorda o robô poucas vezes por dia: se ele acordou às 19h10, vale esperar o reel das 19h30."""
    agora = agora or datetime.now(BRT)
    if atrasado(raiz, agora) or not _config(raiz)["ativo"]:
        return 0
    alvos = [_hora(agora, g[2]) + timedelta(minutes=FOLGA_MIN) for g, (s, c, e) in
             ((next(g for g in GRADE if g[0] == x[0]), x) for x in situacao(raiz, agora)) if e == "ainda não é hora"]
    alvos += [q + timedelta(minutes=3) for q, _ in fila(raiz) if q > agora]
    p = falta_plantao(raiz, agora)
    if p:
        alvos.append(agora + timedelta(minutes=p))
    faltam = [(a - agora).total_seconds() for a in alvos if a > agora]
    return int(min(faltam)) + 5 if faltam and min(faltam) <= maximo * 60 else 0


if __name__ == "__main__":
    if "--resumo" in sys.argv:
        for s, c, e in situacao():
            print(f"{s:12} {e}  {diario().get(s, {}).get('motivo', '')}".rstrip())
        for q, f in fila():
            print("fila:", q.strftime("%d/%m %H:%M"), f.name)
    elif "--espera" in sys.argv:
        print(espera())
    else:
        r = atrasado()
        print(*(r or ()))
