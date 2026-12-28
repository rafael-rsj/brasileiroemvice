"""Métricas do guizo: o que o público fez com cada post (curtiu, comentou, salvou, mandou pra alguém, alcance).

Fecha o ciclo do robô: publica -> mede -> aprende -> escolhe melhor a próxima pauta.
- coletar(): 1x por dia (07:10). Lê os posts recentes pela API oficial e guarda em state/metricas.json.
- resumo_para_ia(): texto curto com o que rende AQUI (por tipo de pauta, tipo de capa e horário); entra no pedido de pauta.
- relatorio_semana(): resumo de segunda-feira no Telegram.

Cuidado com a Meta: curtidas e comentários vêm numa chamada só. Os insights (alcance, salvos, envios) custam uma
chamada por post, então cada post é medido só 2 vezes (com 1 dia e com 7 dias). Se a Meta recusar por permissão,
o robô para de pedir por 7 dias e segue só com curtidas e comentários (nada de ficar batendo em porta fechada).
"""
import json
import re
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARQ = ROOT / "state" / "metricas.json"
BRT = timezone(timedelta(hours=-3))
NOMES_TIPO = {"EVENTO": "evento/rolê", "NOVIDADE": "novidade", "BOMBOU": "bombou", "ALERTA": "alerta", "POLICIA": "polícia",
              "CIDADE": "cidade", "CONVERSA": "post de conversa", "AGENDA": "agenda", "LISTA": "lista", "COMBUSTIVEL": "combustível",
              "REEL": "reel", "?": "outros"}


def _load() -> dict:
    try:
        return json.loads(ARQ.read_text(encoding="utf-8"))
    except Exception:
        return {"posts": {}, "seguidores": []}


def _save(d: dict):
    ARQ.parent.mkdir(parents=True, exist_ok=True)
    ARQ.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _utc(stamp):
    try:
        return datetime.strptime(str(stamp)[:13], "%Y%m%d-%H%M").replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _casa(ts: datetime, mid: str, hist: list, agendas: list) -> dict:
    """Acha no histórico do robô o post que virou esta mídia (pelo id; sem id, pelo horário mais próximo, até 25 min)."""
    for h in hist:
        if h.get("mid") and str(h["mid"]) == str(mid):
            return _ficha(h)
    melhor, dist = None, timedelta(minutes=25)
    for h in list(hist) + [dict(a, _agenda=True) for a in agendas]:
        q = _utc(h.get("quando"))
        if q and abs(ts - q) < dist:
            melhor, dist = h, abs(ts - q)
    return _ficha(melhor) if melhor else {}


def _ficha(h: dict) -> dict:
    if h.get("_agenda"):
        modo = str(h.get("modo"))
        tipo = "REEL" if h.get("reel") else {"fds": "AGENDA", "lista": "LISTA", "combustivel": "COMBUSTIVEL"}.get(modo, "AGENDA")
        return {"titulo": str(h.get("titulo", "")).replace("*", "")[:70], "tipo": tipo, "capa": "foto"}
    tipo = "CONVERSA" if h.get("engajamento") else (h.get("tipo") or "?")
    return {"titulo": str(h.get("titulo", "")).replace("*", "")[:70], "tipo": tipo, "capa": h.get("capa") or "",
            "variante": h.get("variante") or "", "nota": h.get("nota"), "casa": _tem_casa(h)}


def _tem_casa(h: dict) -> bool:
    """O post convidou/marcou o perfil de uma casa ou evento (colab)? Sai do histórico ou do 📌 @ na legenda."""
    return bool(h.get("colab")) or "📌 @" in str((h.get("reel") or {}).get("legenda", ""))


def _sem_permissao(e) -> bool:
    t = str(e).lower()  # \b: o erro 100 (métrica que não existe para reel) era lido como 10 e cegou o robô de 25 a 28/12
    return bool(re.search(r'"code":\s*(10|200)\b|permission|\(#(10|200)\)', t))


def _insights(ig, mid: str) -> dict:
    """Alcance, salvos, envios e interações de um post. Tenta o conjunto completo; se a Meta não aceitar algum nome
    de métrica para aquele formato, tenta o básico. Erro de permissão sobe para quem chamou (para parar de pedir)."""
    for metricas in ("reach,saved,shares,total_interactions,views,follows,profile_visits", "reach,saved,shares,total_interactions,views", "reach,saved,shares", "reach,saved"):
        try:
            r = ig._get(f"{mid}/insights", metric=metricas)
        except Exception as e:
            if _sem_permissao(e):
                raise
            continue
        out = {}
        for m in r.get("data", []):
            v = (m.get("values") or [{}])[0].get("value")
            if v is None:
                v = (m.get("total_value") or {}).get("value")
            if isinstance(v, (int, float)):
                out[m.get("name")] = int(v)
        return out
    return {}


def pontos(p: dict) -> int:
    """Nota de resposta do público: seguir a página vale mais que tudo; mandar pra alguém e salvar
    valem mais que curtir (é o que faz a página crescer)."""
    return int((p.get("likes") or 0) + 2 * (p.get("comments") or 0) + 3 * (p.get("saved") or 0) + 4 * (p.get("shares") or 0)
               + 8 * (p.get("follows") or 0))


def coletar(hist: list, agendas: list) -> int:
    from instagram import IG
    ig = IG()
    st = _load()
    posts = st.setdefault("posts", {})
    agora = datetime.now(timezone.utc)
    hoje = datetime.now(BRT).strftime("%Y-%m-%d")
    try:  # seguidores: 1 número por dia (o relatório mostra o crescimento)
        me = ig._get(ig.user, fields="followers_count,media_count")
        if isinstance(me.get("followers_count"), int):
            seg = [s for s in st.setdefault("seguidores", []) if s.get("dia") != hoje]
            seg.append({"dia": hoje, "n": me["followers_count"]})
            st["seguidores"] = seg[-400:]
    except Exception as e:
        print("[métricas] seguidores indisponível:", str(e)[:140])
    try:
        media = ig._get(f"{ig.user}/media", limit=30,
                        fields="id,caption,media_type,media_product_type,permalink,timestamp,like_count,comments_count")["data"]
    except Exception as e:
        print("[métricas] não consegui listar os posts:", str(e)[:200])
        _save(st)
        return len(posts)
    recusas = 0
    amanha = (datetime.now(BRT) + timedelta(days=1)).strftime("%Y-%m-%d")
    pedir = not hoje < str(st.get("insights_pausa_ate", "")) <= amanha  # pausa antiga de 7 dias não vale mais
    for m in media:
        try:
            ts = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        except Exception:
            continue
        idade = (agora - ts).total_seconds() / 3600
        if idade > 24 * 30:
            continue
        p = posts.setdefault(m["id"], {})
        if not p.get("titulo"):
            p.update(_casa(ts, m["id"], hist, agendas))
            if not p.get("titulo"):
                p.update(titulo=" ".join((m.get("caption") or "").split())[:70], tipo="?")
        if "casa" not in p:
            p["casa"] = "📌 @" in (m.get("caption") or "")
        if m.get("media_product_type") == "REELS" or m.get("media_type") == "VIDEO":
            p["tipo"] = "REEL"
        p.update(quando=ts.astimezone(BRT).strftime("%Y-%m-%d %H:%M"), link=m.get("permalink", ""), formato=m.get("media_type", ""),
                 likes=m.get("like_count") or 0, comments=m.get("comments_count") or 0, idade_h=int(idade))
        if 3 <= idade <= 24 * 14 and (p["casa"] or "colabs" in p or any(h.get("mid") == m["id"] and h.get("colab") for h in hist)):
            _colabs(ig, st, m["id"], p)  # o convite pode ser aceito dias depois: relê por 2 semanas
        # insights: 2 leituras por post (com 1 dia e com 7 dias)
        fase = 2 if idade >= 24 * 7 else (1 if idade >= 22 else 0)
        # posts medidos antes de 24/12 não tinham "seguidores ganhos": relê uma vez
        if pedir and (fase > int(p.get("fase") or 0) or (fase and not p.get("v2") and p.get("tipo") != "REEL")):
            p["v2"] = True
            try:
                ins = _insights(ig, m["id"])
            except Exception as e:
                recusas += 1  # um post recusado não derruba a medição de todos (ficou cego de 26/12 a 2/1 por um erro só)
                st["insights_erro"] = f"{datetime.now(BRT):%Y-%m-%d} {m.get('media_type')}: {str(e)[:300]}"
                if recusas >= 3:
                    st["insights_pausa_ate"] = (datetime.now(BRT) + timedelta(days=1)).strftime("%Y-%m-%d")
                    pedir = False
                print("[métricas] a Meta não liberou os insights (alcance/salvos/envios). Sigo só com curtidas e comentários "
                      "e tento de novo na próxima rodada:", str(e)[:160])
                ins = None
            if ins is not None:
                p["fase"] = fase
                for k_api, k in (("reach", "reach"), ("saved", "saved"), ("shares", "shares"), ("views", "views"),
                                 ("follows", "follows"), ("profile_visits", "visitas")):
                    if k_api in ins:
                        p[k] = ins[k_api]
        p["pontos"] = pontos(p)
    # guarda só os últimos 120 dias
    corte = (datetime.now(BRT) - timedelta(days=120)).strftime("%Y-%m-%d")
    st["posts"] = {k: v for k, v in posts.items() if str(v.get("quando", "9999")) >= corte}
    st["atualizado"] = datetime.now(BRT).strftime("%Y-%m-%d %H:%M")
    _save(st)
    return len(st["posts"])


def _colabs(ig, st, mid, p):
    """Quem foi convidado para colab neste post e quem aceitou. Duas recusas da Meta e só tenta de novo amanhã."""
    hoje = datetime.now(BRT).strftime("%Y-%m-%d")
    if st.get("colab_pausa") == hoje:
        return
    try:
        dados = ig._get(f"{mid}/collaborators", fields="username,invite_status").get("data") or []
        p["colabs"] = {str(c.get("username", "")).lower(): "accept" in str(c.get("invite_status", "")).lower() for c in dados if c.get("username")}
    except Exception as e:
        st["colab_recusas"] = st.get("colab_recusas", 0) + 1
        st["colab_erro"] = f"{hoje}: {re.sub(r'access_token=[^& ]+', '', str(e))[:250]}"
        if st["colab_recusas"] >= 2:
            st["colab_pausa"], st["colab_recusas"] = hoje, 0


def quem_aceita(st=None) -> dict:
    """{perfil: (aceitou, convidado)} nos últimos 120 dias."""
    out = {}
    for p in (st or _load()).get("posts", {}).values():
        for u, ok in (p.get("colabs") or {}).items():
            a, n = out.get(u, (0, 0))
            out[u] = (a + bool(ok), n + 1)
    return out


def _recentes(dias=30, idade_min_h=22) -> list[dict]:
    corte = (datetime.now(BRT) - timedelta(days=dias)).strftime("%Y-%m-%d")
    return [p for p in _load().get("posts", {}).values()
            if str(p.get("quando", "")) >= corte and (p.get("idade_h") or 0) >= idade_min_h]


def _media(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs)) if xs else 0


def _grupos(ps, chave, minimo=2):
    g = {}
    for p in ps:
        g.setdefault(chave(p), []).append(p)
    out = [(k, len(v), _media([x["pontos"] for x in v]), _media([x.get("reach") for x in v])) for k, v in g.items() if k and len(v) >= minimo]
    return sorted(out, key=lambda x: -x[2])


def _capa(p):
    c = p.get("capa") or ""
    return "com foto" if c in ("foto", "pronta") else ("só texto" if c else "")


def _turno(p):
    try:
        h = int(str(p.get("quando", ""))[11:13])
    except ValueError:
        return ""
    return "manhã (até 12h)" if h < 12 else ("tarde (12h às 18h)" if h < 18 else "noite (depois das 18h)")


def resumo_para_ia(minimo=8) -> str:
    """Poucas linhas, só com o que tem base. Com a página pequena quase todo post fica perto de zero, e média de
    número pequeno é ruído: nesse caso o resumo mostra só os posts que SAÍRAM DA CURVA (é com eles que se aprende)."""
    ps = _recentes()
    if len(ps) < minimo:
        return ""
    pts = sorted(p["pontos"] for p in ps)
    mediana = statistics.median(pts)
    ln = [f"Base: {len(ps)} posts dos últimos 30 dias. Pontos = curtidas + 2x comentários + 3x salvos + 4x envios. "
          f"Post típico (mediana): {mediana:g} pts."]
    fora = [p for p in sorted(ps, key=lambda p: -p["pontos"]) if p["pontos"] >= max(20, 5 * mediana)][:4]
    if fora:
        ln.append("Saíram da curva (o tipo de pauta que faz o guizo crescer; procure a PRÓXIMA parecida, sem repetir o assunto): "
                  + " | ".join(f"\"{p['titulo'][:52]}\" [{NOMES_TIPO.get(p.get('tipo'), p.get('tipo'))}] {p['pontos']} pts" for p in fora) + ".")
    seg = [p for p in sorted(ps, key=lambda p: -(p.get("follows") or 0)) if (p.get("follows") or 0) >= 2][:4]
    if seg:
        ln.append("Trouxeram SEGUIDOR (o que mais importa): " + " | ".join(f"\"{p['titulo'][:52]}\" +{p['follows']}" for p in seg) + ".")
    com = [p["reach"] for p in ps if p.get("casa") and p.get("reach") is not None]
    sem = [p["reach"] for p in ps if not p.get("casa") and p.get("reach") is not None]
    if len(com) >= 4 and len(sem) >= 4 and statistics.median(com) >= 1.5 * max(statistics.median(sem), 1):
        ln.append(f"Post que marca a casa ou o evento alcança {statistics.median(com):g} contas (mediana) contra {statistics.median(sem):g} sem marcar: "
                  "entre duas pautas parecidas, prefira a que tem um perfil pra convidar, e preencha perfil_instagram quando a fonte disser.")
    if mediana >= 5:  # só compara grupos quando os números deixam de ser ruído
        def grupos(chave, minimo_g=3):
            g = {}
            for p in ps:
                g.setdefault(chave(p), []).append(p["pontos"])
            return sorted(((k, len(v), statistics.median(v)) for k, v in g.items() if k and len(v) >= minimo_g), key=lambda x: -x[2])
        for rotulo, chave in (("Por tipo de pauta", lambda p: NOMES_TIPO.get(p.get("tipo"), p.get("tipo"))), ("Por capa", _capa), ("Por horário", _turno)):
            g = grupos(chave)
            if len(g) > 1:
                ln.append(f"{rotulo} (mediana): " + "; ".join(f"{k} = {m:g} pts ({n} posts)" for k, n, m in g) + ".")
    else:
        zeros = sum(1 for x in pts if x == 0)
        ln.append(f"{zeros} de {len(ps)} posts ficaram sem nenhuma reação: notícia morna, aviso genérico e post sem gancho não rendem nada aqui. "
                  "Na dúvida entre postar algo morno e pular, pule.")
    return "\n".join(ln) if len(ln) > 1 else ""


def recomendacoes(ps: list) -> list[str]:
    """O que fazer mais e o que parar, tirado dos números do mês (mínimo de 4 posts de cada tipo pra valer)."""
    ps = [p for p in ps if p.get("reach") is not None]
    med = lambda xs: statistics.median(xs) if xs else 0
    out = []
    g = {}
    for p in ps:
        g.setdefault(NOMES_TIPO.get(p.get("tipo"), p.get("tipo")), []).append(p)
    g = sorted(((k, med([p["reach"] for p in v]), len(v)) for k, v in g.items() if k and len(v) >= 4), key=lambda x: -x[1])
    if len(g) > 1 and g[0][1] >= 1.3 * max(1, g[-1][1]):
        out.append(f"• Faz mais {g[0][0]}: alcance típico {g[0][1]:g} (o de {g[-1][0]} é {g[-1][1]:g}).")
    com, sem = [p["reach"] for p in ps if p.get("casa")], [p["reach"] for p in ps if not p.get("casa")]
    if len(com) >= 4 and len(sem) >= 4 and med(com) >= 1.3 * max(1, med(sem)):
        out.append(f"• Marca a casa ou o evento e pede colab: alcance típico {med(com):g} com perfil marcado e {med(sem):g} sem.")
    env = max(ps, key=lambda p: p.get("shares") or 0, default=None)
    if env and (env.get("shares") or 0) >= 10:
        out.append(f"• O campeão de envios do mês foi \"{env['titulo'][:50]}\" ({env['shares']}). Vale um parecido.")
    return out


def relatorio_semana(qualidade: list | None = None) -> str:
    """Relatório de segunda no Telegram: como foi a semana e o que puxar na próxima."""
    st = _load()
    ps = _recentes(7, 0)
    if not ps:
        return ""
    ln = [f"📊 Semana do guizo ({len(ps)} posts no feed)"]
    seg = st.get("seguidores", [])
    if seg:
        antes = next((s["n"] for s in seg if s["dia"] >= (datetime.now(BRT) - timedelta(days=7)).strftime("%Y-%m-%d")), seg[0]["n"])
        ln.append(f"Seguidores: {seg[-1]['n']} ({seg[-1]['n'] - antes:+d} na semana)")
    alc = [p.get("reach") for p in ps if p.get("reach")]
    if alc:
        ln.append(f"Alcance somado: {sum(alc)} · salvos: {sum(p.get('saved') or 0 for p in ps)} · envios: {sum(p.get('shares') or 0 for p in ps)}")
    ln.append(f"Curtidas: {sum(p.get('likes') or 0 for p in ps)} · comentários: {sum(p.get('comments') or 0 for p in ps)}")
    novos = [p for p in sorted(ps, key=lambda p: -(p.get("follows") or 0)) if p.get("follows")][:3]
    if novos:
        ln.append("Trouxeram seguidor: " + "; ".join(f"{p['titulo'][:45]} (+{p['follows']})" for p in novos))
    ac = sorted(quem_aceita(st).items(), key=lambda x: (-x[1][0], x[1][1]))
    if ac:
        ln.append("Colab: " + "; ".join(f"@{u} aceitou {a} de {n}" for u, (a, n) in ac[:6]))
    ordem = sorted(ps, key=lambda p: -p["pontos"])
    ln.append("\nO que mais rendeu:")
    for p in ordem[:3]:
        extra = f", alcance {p['reach']}" if p.get("reach") else ""
        ln.append(f"• {p['titulo'][:60]} — {p['pontos']} pts ({p.get('likes', 0)} curtidas, {p.get('comments', 0)} coment.{extra})\n  {p.get('link', '')}")
    if len(ordem) > 3:
        p = ordem[-1]
        ln.append(f"\nO que menos rendeu: {p['titulo'][:60]} — {p['pontos']} pts")
    mes = _recentes()
    if mes:
        med = statistics.median(p["pontos"] for p in mes)
        fora = [p for p in sorted(mes, key=lambda p: -p["pontos"]) if p["pontos"] >= max(20, 5 * med)][:3]
        zeros = sum(1 for p in mes if p["pontos"] == 0)
        ln.append(f"\nNo mês: post típico faz {med:g} pts; {zeros} de {len(mes)} ficaram sem nenhuma reação.")
        if fora:
            ln.append("Saíram da curva: " + "; ".join(f"{p['titulo'][:45]} ({p['pontos']})" for p in fora) + ".")
    if qualidade:
        corte = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y%m%d")
        q = [x for x in qualidade if str(x.get("quando", "")) >= corte and isinstance(x.get("nota"), (int, float))]
        if q:
            baixos = [x for x in q if x["nota"] < 7]
            ln.append(f"\nPortão de qualidade: nota média {statistics.mean(x['nota'] for x in q):.1f} em {len(q)} artes"
                      + (f"; {len(baixos)} saíram abaixo de 7" if baixos else "; nenhuma abaixo de 7") + ".")
    rec = recomendacoes(mes)
    if rec:
        ln.append("\n👉 Pra próxima semana:\n" + "\n".join(rec))
    if st.get("insights_pausa_ate", "") > datetime.now(BRT).strftime("%Y-%m-%d"):
        ln.append("\nObs.: a Meta não liberou alcance, salvos e envios para o robô; os pontos estão só com curtidas e comentários.")
    return "\n".join(ln)


def secao_desempenho(qualidade: list | None = None, dias: int = 30) -> str:
    """Seção "## Desempenho" do manual vivo (config/aprendizados.md), refeita toda segunda com os números reais:
    alcance, envios e salvos por tipo de pauta e de capa, o que saiu da curva e se a nota do portão bate com o resultado.
    A IA lê essa seção antes de escolher pauta; o Rafael lê pra saber o que está funcionando."""
    ps = [p for p in _recentes(dias) if p.get("reach") is not None]
    if len(ps) < 6:
        return ""
    med = lambda xs: statistics.median(xs) if xs else 0
    alc = med([p["reach"] for p in ps])
    ln = [f"- Atualizado em {datetime.now(BRT):%d/%m/%Y} com {len(ps)} posts dos últimos {dias} dias (números reais da API). "
          f"Alcance típico (mediana): {alc:g} contas por post."]
    fora = sorted([p for p in ps if p["reach"] >= max(150, 4 * alc)], key=lambda p: -p["reach"])[:4]
    if fora:
        ln.append("- Saíram da curva: " + "; ".join(
            f"\"{p['titulo'][:50]}\" ({NOMES_TIPO.get(p.get('tipo'), p.get('tipo'))}, alcance {p['reach']}, {p.get('shares') or 0} envios)" for p in fora)
            + ". Procure a próxima pauta parecida com essas (sem repetir o assunto).")
    def grupo(chave, rotulo, minimo=3):
        g = {}
        for p in ps:
            k = chave(p)
            if k:
                g.setdefault(k, []).append(p["reach"])
        g = sorted(((k, len(v), med(v)) for k, v in g.items() if len(v) >= minimo), key=lambda x: -x[2])
        if len(g) > 1:
            ln.append(f"- {rotulo} (alcance mediano): " + "; ".join(f"{k} = {m:g} ({n} posts)" for k, n, m in g) + ".")
    grupo(lambda p: NOMES_TIPO.get(p.get("tipo"), p.get("tipo")), "Por tipo de pauta")
    grupo(_capa, "Por capa")
    grupo(_turno, "Por horário")
    env = sum(p.get("shares") or 0 for p in ps)
    salv = sum(p.get("saved") or 0 for p in ps)
    ln.append(f"- Envios somados: {env}; salvos: {salv}. Envio é o que faz o post sair da bolha dos seguidores: pauta que a pessoa manda no grupo vale mais que pauta que ela só curte.")
    # a nota do portão de qualidade prevê o resultado?
    notas = [(p.get("nota"), p["reach"]) for p in ps if isinstance(p.get("nota"), (int, float))]
    altas, baixas = [r for n, r in notas if n >= 8], [r for n, r in notas if n < 7]
    if len(altas) >= 2 and len(baixas) >= 2:
        ln.append(f"- Portão de qualidade: arte nota 8+ teve alcance mediano {med(altas):g}; abaixo de 7, {med(baixas):g}.")
    seg = [p for p in sorted(ps, key=lambda p: -(p.get("follows") or 0)) if p.get("follows")][:4]
    if seg:
        ln.append(f"- Seguidores ganhos direto nos posts: {sum(p.get('follows') or 0 for p in ps)}. Os que mais trouxeram: "
                  + "; ".join(f"\"{p['titulo'][:50]}\" (+{p['follows']})" for p in seg) + ".")
    grupo(lambda p: "marcando a casa/evento" if p.get("casa") else "sem marcar ninguém", "Com e sem perfil marcado")
    zeros = sum(1 for p in ps if not p.get("likes") and not p.get("shares"))
    if zeros:
        ln.append(f"- {zeros} de {len(ps)} posts não tiveram nenhuma curtida nem envio. Na dúvida entre postar algo morno e pular, pule.")
    return "\n".join(ln)


def grava_desempenho(arq, qualidade=None) -> bool:
    """Troca (ou cria) a seção ## Desempenho do manual vivo. As outras seções, escritas pelo Rafael, não são tocadas."""
    txt = secao_desempenho(qualidade)
    if not txt:
        return False
    s = arq.read_text(encoding="utf-8")
    bloco = "## Desempenho\n(seção automática: o robô reescreve toda segunda com os números reais; não editar à mão)\n" + txt + "\n"
    import re as _re
    if "## Desempenho" in s:
        s = _re.sub(r"## Desempenho\n.*?(?=\n## |\Z)", bloco.rstrip("\n"), s, flags=_re.S)
    else:
        s = s.rstrip("\n") + "\n\n" + bloco
    arq.write_text(s if s.endswith("\n") else s + "\n", encoding="utf-8")
    return True
