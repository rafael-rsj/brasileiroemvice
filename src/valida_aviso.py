"""Confere um aviso escrito por um agente ANTES de ir pra fila. Uso: python3 src/valida_aviso.py config/fila/aviso-xxx.json
Diz OK ou lista o que falta. Quem desenha a capa (com a faixa) é o robô: o arquivo não leva slides."""
import json
import re
import sys
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRT = timezone(timedelta(hours=-3))
MAX_DIA = 3   # avisos de agente por dia
VAZIAS = set("para pela pelo com sem dos das nos nas uma que por mais hoje cascavel esta neste nesta foi vai tem ate".split())


def _pal(t):
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()
    return {p for p in re.findall(r"[a-z]{3,}", t) if p not in VAZIAS}


def _hist(raiz):
    try:
        h = json.loads((raiz / "state" / "history.json").read_text(encoding="utf-8"))
        return h if isinstance(h, list) else []
    except Exception:
        return []


def _quando(h):
    try:
        return datetime.strptime(str(h.get("quando"))[:13], "%Y%m%d-%H%M").replace(tzinfo=timezone.utc).astimezone(BRT)
    except ValueError:
        return None


def erros(d, raiz=ROOT, agora=None, nome="") -> list:
    agora = agora or datetime.now(BRT)
    e, t = [], re.sub(r"\*", "", str(d.get("titulo") or ""))
    if not 12 <= len(t) <= 52:
        e.append(f"título com {len(t)} letras (de 12 a 52)")
    if d.get("tipo") != "ALERTA" or not d.get("urgente"):
        e.append('precisa de "tipo": "ALERTA" e "urgente": true')
    if d.get("slides"):
        e.append("não leva slides: o robô desenha")
    for c, n in (("slide2_texto", 60), ("legenda", 120), ("fonte_principal", 3), ("busca_foto", 4)):
        if len(str(d.get(c) or "")) < n:
            e.append(f"falta {c}")
    f = [u for u in d.get("fontes_lidas") or [] if str(u).startswith("http")]
    donos = {re.sub(r"^www\.", "", u.split("/")[2]) for u in f}
    if not f or (len(donos) < 2 and not d.get("fonte_oficial")):
        e.append('fontes_lidas: 2 sites diferentes, ou 1 com "fonte_oficial": true (órgão, empresa ou organizador)')
    if "Fonte" in str(d.get("legenda") or ""):
        e.append("tire a linha de fonte da legenda: o robô põe sozinho a partir de fonte_principal")
    try:
        q = datetime.fromisoformat(d["publicar_em"]).replace(tzinfo=BRT)
        if not 7 <= q.hour < 23:
            e.append("nada sai entre 23h e 7h")
        if not agora - timedelta(minutes=30) <= q <= agora + timedelta(hours=16):
            e.append("publicar_em tem de ser agora ou nas próximas horas")
    except (KeyError, ValueError, TypeError):
        e.append("publicar_em inválido (AAAA-MM-DDTHH:MM)")
    rec = [(x, _quando(x)) for x in _hist(raiz)]
    alvo = _pal(t)
    for x, qx in rec:  # o mesmo assunto nos últimos 3 dias só com novidade declarada
        if qx and agora - qx < timedelta(days=3) and len(alvo & _pal(x.get("titulo"))) >= 2 and not d.get("novidade"):
            e.append(f"parecido com \"{x.get('titulo')}\" ({qx:%d/%m %H:%M}); se há fato novo, explique em \"novidade\"")
    for o in (raiz / "config" / "fila").glob("*.json"):
        if o.name == nome:
            continue
        try:
            od = json.loads(o.read_text(encoding="utf-8"))
        except Exception:
            continue
        if str(od.get("publicar_em"))[:10] == str(d.get("publicar_em"))[:10] and len(alvo & _pal(od.get("titulo"))) >= 2:
            e.append(f"já tem na fila de hoje: {od.get('titulo')}")
    if sum(1 for x, qx in rec if x.get("agente") and qx and qx.date() == agora.date()) >= MAX_DIA:
        e.append(f"já saíram {MAX_DIA} avisos de agente hoje")
    return e


if __name__ == "__main__":
    p = Path(sys.argv[1])
    r = erros(json.loads(p.read_text(encoding="utf-8")), nome=p.name)
    print("OK, pode enviar" if not r else "NÃO ENVIE:\n- " + "\n- ".join(r))
    sys.exit(1 if r else 0)
