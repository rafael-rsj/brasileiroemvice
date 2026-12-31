"""Simula os próximos dias da fila sem publicar nada: anda o relógio de 10 em 10 minutos num clone e mostra o que sai e quando.
Uso: python3 testes/simula_mes.py [dias]   (ATRASO = item que sairia mais de 30 min depois; COLADO = dois posts do feed em menos de 1 h30)"""
import json, shutil, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))
import fiscal  # noqa: E402


def simula(raiz=RAIZ, dias=45, inicio=None):
    """[(hora, nome, story, comercial, atraso, colado)] e a lista do que sobrou na fila."""
    ag = inicio or datetime.now(fiscal.BRT).replace(minute=0, second=0, microsecond=0)
    fim, saiu, ultimo = ag + timedelta(days=dias), [], None
    with tempfile.TemporaryDirectory() as t:
        r = Path(t)
        for p in ("config", "state"):
            shutil.copytree(raiz / p, r / p)
        (r / "state" / "acesso.json").write_text("{}")
        arq = r / "state" / "history.json"
        while ag < fim:
            for _ in range(6):
                x = fiscal.atrasado(r, ag)
                if not x:
                    break
                cmd, slot = x
                if cmd == "plantao":
                    (r / "state" / "plantao.json").write_text(json.dumps({"ultima": ag.isoformat()}))
                elif cmd == "pronto":
                    f = r / "config" / "fila" / f"{slot[5:]}.json"
                    f = f if f.exists() else r / "config" / "pronto.json"
                    d = json.loads(f.read_text(encoding="utf-8"))
                    f.unlink()
                    st, com = bool(d.get("so_story")), fiscal.comercial(d)
                    atraso = ag.replace(tzinfo=None) - datetime.fromisoformat(d["publicar_em"]) if d.get("publicar_em") else timedelta(0)
                    colado = not st and ultimo is not None and ag - ultimo < timedelta(minutes=90)
                    saiu.append((ag, slot[5:], st, com, atraso if atraso > timedelta(minutes=30) else None, colado))
                    if not st:
                        ultimo = ag
                        h = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else []
                        h.append({"titulo": d.get("titulo", ""), "tipo": d.get("tipo"), "quando": ag.astimezone(timezone.utc).strftime("%Y%m%d-%H%M"), **({"comercial": True} if com else {})})
                        arq.write_text(json.dumps(h))
                else:
                    fiscal.anota(slot, "feito", r, ag)
            ag += timedelta(minutes=10)
        return saiu, sorted(f.stem for f in (r / "config" / "fila").glob("*.json"))


if __name__ == "__main__":
    saiu, sobrou = simula(dias=int(sys.argv[1]) if len(sys.argv) > 1 else 45)
    for q, n, st, com, at, col in saiu:
        print(f"{q:%d/%m %H:%M}", n, "(story)" if st else "", "(comercial)" if com else "", f"ATRASO {at}" if at else "", "COLADO" if col else "")
    print("não saiu:", sobrou or "nada")
