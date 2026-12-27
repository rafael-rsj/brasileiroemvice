"""Revisor: checagens que não dependem de opinião, feitas antes de publicar.

A nota da arte continua no writer.revisar_arte (a IA olha a capa). Aqui ficam os erros que já foram ao ar uma vez:
título sem o número ("comércio até h"), a mesma foto três vezes, evento vencido e evento de outra cidade.
"""
import io
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAPAS = ROOT / "state" / "capas.json"
BRT = timezone(timedelta(hours=-3))


def titulo_ruim(t: str) -> str:
    """Motivo do problema no título, ou vazio."""
    s = " ".join(re.sub(r"[*_]", "", t or "").split())
    if len(s) < 6:
        return "título vazio ou curto demais"
    if re.search(r"\b(até|às|as|por|de|com|faz|há|a partir de)\s+(as\s+|às\s+)?(h|mil|milhões|anos|reais|%|°c?|km)\b", s, re.I):
        return "título perdeu o número"
    if re.search(r"R\$\s*(?!\s*\d)", s):
        return "R$ sem valor"
    if re.search(r"(?<!\w)(de|da|do|das|dos|em|na|no|com|para|pra|por|e|ou|até|às|que)$", s, re.I):
        return "título cortado no meio"
    if s.endswith(("...", "…")):
        return "título cortado com reticências"
    if re.search(r"\{|\}|undefined|\bNone\b|\bnull\b|\bnan\b|<[a-z/]", s):
        return "sobrou código no título"
    return ""


# ------------------------------------------------------------------ foto repetida
def impressao(img_bytes: bytes) -> str:
    """Impressão digital da foto (dHash 64 bits): igual mesmo com outro tamanho, compressão ou endereço."""
    from PIL import Image
    im = Image.open(io.BytesIO(img_bytes)).convert("L").resize((9, 8))
    px = im.tobytes()
    bits = "".join("1" if px[l * 9 + c] > px[l * 9 + c + 1] else "0" for l in range(8) for c in range(8))
    return f"{int(bits, 2):016x}"


def distancia(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def _capas() -> list:
    try:
        return json.loads(CAPAS.read_text(encoding="utf-8"))
    except Exception:
        return []


def ja_usada(img_bytes: bytes, dias=10) -> str:
    """Título do post recente que usou esta mesma foto na capa, ou vazio."""
    try:
        h = impressao(img_bytes)
    except Exception:
        return ""
    corte = (datetime.now(BRT) - timedelta(days=dias)).strftime("%Y-%m-%d")
    return next((c["titulo"] for c in reversed(_capas()) if c["dia"] >= corte and distancia(h, c["h"]) <= 5), "")


def guarda_capa(img_bytes: bytes, titulo: str):
    try:
        h = impressao(img_bytes)
    except Exception:
        return
    c = _capas() + [{"dia": datetime.now(BRT).strftime("%Y-%m-%d"), "h": h, "titulo": titulo[:80]}]
    CAPAS.parent.mkdir(exist_ok=True)
    CAPAS.write_text(json.dumps(c[-120:], ensure_ascii=False, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ eventos
def _em_andamento(e: dict, dia: date) -> bool:
    """Começou antes do período mas ainda está valendo (férias no Zoo, exposição, feira de vários dias)?"""
    txt = f"{e.get('quando', '')} {e.get('dia', '')} {e.get('por_que_ir', '')}".lower()
    if re.search(r"\baté\b|em cartaz|todos os dias|diariamente|terça a|segunda a", txt):
        return True
    palavras = {w for w in re.findall(r"[a-zà-ú0-9]{4,}", str(e.get("nome", "")).lower())}
    try:
        autos = json.loads((ROOT / "state" / "eventos_auto.json").read_text(encoding="utf-8")).get("eventos", [])
    except Exception:
        autos = []
    for a in autos:
        if str(a.get("data", "")) <= dia.isoformat() <= str(a.get("ate") or ""):
            comuns = palavras & set(re.findall(r"[a-zà-ú0-9]{4,}", str(a.get("nome", "")).lower()))
            if comuns and len(comuns) >= min(2, len(palavras)):
                return True
    return False


def acerta_horas(legenda: str, evs: list) -> str:
    """O horário da legenda é o mesmo do vídeo (o cartaz corrigiu "Ressaca Natalina" para 22h e a legenda ficou sem hora)."""
    out = []
    for l in legenda.split("\n"):
        if l.startswith("🔹"):
            iguais = [e for e in evs if e.get("hora") and str(e.get("nome", "")).lower() and str(e["nome"]).lower() in l.lower()]
            if len(iguais) == 1 and re.fullmatch(r"\d{1,2}h(\d{2})?", str(iguais[0]["hora"]).strip()):
                hora = str(iguais[0]["hora"]).strip()
                if re.match(rf"🔹\s*{hora}\b", l):  # já está com o horário (inclusive "16h às 20h")
                    out.append(l)
                    continue
                corpo = re.sub(r"^🔹\s*(\d{1,2}h(\d{2})?(\s*(às|a|até)\s*\d{1,2}h(\d{2})?)?\s*,\s*)?", "", l)
                l = f"🔹 {str(iguais[0]['hora']).strip()}, {corpo}"
        out.append(l)
    return "\n".join(out)


def limpa_legenda(legenda: str, todos: list, ficaram: list) -> str:
    """Tira da legenda a linha do evento que a revisão tirou da arte (e o cabeçalho do dia que ficou vazio)."""
    pal = lambda t: set(re.findall(r"[a-zà-ú0-9]{3,}", str(t).lower()))
    nomes_ok = [pal(e.get("nome")) for e in ficaram]
    fora = [p for p in (pal(e.get("nome")) for e in todos if e not in ficaram) if p and p not in nomes_ok]
    if not fora:
        return legenda
    linhas = []
    for l in legenda.split("\n"):
        p = pal(l)
        if l.strip().startswith("🔹") and any(f <= p for f in fora) and not any(k and k <= p for k in nomes_ok):
            continue
        linhas.append(l)
    out = []
    for i, l in enumerate(linhas):
        if l.strip().startswith("🗓") and not any(x.strip().startswith("🔹") for x in linhas[i + 1:i + 2]):
            continue
        out.append(l)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


def equilibra(evs: list, n: int) -> list:
    """Escolhe n eventos dividindo as vagas entre os dias e variando as casas, sem mudar a ordem da lista.
    (24/12: o reel do fim de semana pegava os 7 primeiros e saía sem nenhum evento de domingo.)"""
    if len(evs) <= n:
        return list(evs)
    dias = {}
    for i, e in enumerate(evs):
        dias.setdefault(str(e.get("data") or ""), []).append(i)
    casa = lambda i: re.sub(r"\W+", "", str(evs[i].get("onde") or i).lower())
    escolhidos, usadas = [], set()
    while len(escolhidos) < n:
        for fila in dias.values():
            if fila and len(escolhidos) < n:
                i = next((x for x in fila if casa(x) not in usadas), fila[0])
                fila.remove(i)
                usadas.add(casa(i))
                escolhidos.append(i)
    return [evs[i] for i in sorted(escolhidos)]


FECHADO = re.compile(r"só (para )?convidad|somente convidad|by invitation|não (estará|estar[aá]|abre|será) abert[ao]? ?ao público|evento (fechado|privado)|"
                     r"festa (fechada|privada)|cancelad[ao]|esgotad[ao]", re.I)


def bloqueado(e: dict) -> bool:
    """Evento fechado/cancelado (pelo texto) ou na lista eventos_bloqueados do settings.yaml ("AAAA-MM-DD termo")."""
    txt = " ".join(str(e.get(k, "")) for k in ("nome", "onde", "info", "por_que_ir", "perfil", "perfil_instagram", "preco"))
    if FECHADO.search(txt):
        return True
    try:
        import yaml
        lista = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8")).get("eventos_bloqueados") or []
    except Exception:
        lista = []
    for b in lista:
        dia, _, termo = str(b).partition(" ")
        if termo and str(e.get("data", ""))[:10] == dia and termo.lower() in txt.lower():
            return True
    return False


def confirmado(e: dict) -> bool:
    """O evento está no radar (post da própria casa) com esta mesma data? Então o texto está certo, mesmo que o cartaz seja outro."""
    pal = lambda t: set(re.findall(r"[a-zà-ú0-9]{3,}", str(t).lower()))
    try:
        autos = json.loads((ROOT / "state" / "eventos_auto.json").read_text(encoding="utf-8")).get("eventos", [])
    except Exception:
        return False
    n = pal(e.get("nome"))
    return bool(n) and any(str(a.get("data")) == str(e.get("data")) and (n <= pal(a.get("nome")) or (pal(a.get("nome")) and pal(a.get("nome")) <= n)) for a in autos)


def eventos_validos(evs: list, d0: date, d1: date) -> list:
    """Tira evento fora do período, de outra cidade ou repetido. Evento sem data continua (pode estar em cartaz)."""
    from events import fora_de_cascavel
    ok, vistos = [], set()
    for e in evs:
        nome = str(e.get("nome", "")).strip()
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(e.get("data", "")).strip())
        motivo = ""
        if not nome:
            motivo = "sem nome"
        elif fora_de_cascavel(e):
            motivo = "outra cidade"
        elif bloqueado(e):
            motivo = "fechado, cancelado ou bloqueado"
        elif m:
            try:
                d = date(*map(int, m.groups()))
                if d < d0 and _em_andamento(e, d0):
                    e["data"] = d0.isoformat()  # a arte mostra o dia do período, não o dia em que começou
                elif not d0 <= d <= d1:
                    motivo = f"data {d:%d/%m} fora de {d0:%d/%m} a {d1:%d/%m}"
            except ValueError:
                motivo = "data impossível"
        chave = (re.sub(r"\W+", "", nome.lower()), str(e.get("data", "")))
        if not motivo and chave in vistos:
            motivo = "repetido"
        if motivo:
            print(f"[revisor] evento fora: {nome} ({motivo})")
            continue
        vistos.add(chave)
        ok.append(e)
    return ok
