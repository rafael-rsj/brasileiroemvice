"""Trilhas dos reels geradas no Lyria (Google, pela mesma GEMINI_API_KEY das imagens).
config/musicas.yaml traz {nome: descrição}; o comando "musicas" gera as que faltam em media/musicas/<nome>.mp3.
Só instrumental (sem voz), 30 s, pra tocar por baixo do reel. O Rafael ouve e aprova em config/settings.yaml (musicas_reel)."""
import base64
import os
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
PASTA = ROOT / "media" / "musicas"
API = "https://generativelanguage.googleapis.com/v1beta"
BASE = ("Instrumental only, absolutely no vocals, no singing, no lyrics, no spoken words. "
        "Loop-friendly background track for a short social media video, clean modern mix, strong clear beat from the first second.")


def _modelos():
    r = requests.get(f"{API}/models", params={"pageSize": 1000}, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=30)
    r.raise_for_status()
    ms = [m["name"].split("/")[-1] for m in r.json().get("models", []) if "lyria" in m["name"]]
    ordem = lambda m: (0 if "clip" in m else 1, 0 if "3.5" in m else 1)
    print("Modelos de música:", ms)
    return sorted(ms, key=ordem) or ["lyria-3-clip-preview"]


def gerar(nome: str, descricao: str) -> Path | None:
    PASTA.mkdir(parents=True, exist_ok=True)
    out = PASTA / f"{nome}.mp3"
    if out.exists():
        return out
    for modelo in _modelos()[:3]:
        try:
            r = requests.post(f"{API}/models/{modelo}:generateContent", headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
                              json={"contents": [{"parts": [{"text": f"{descricao.strip()} {BASE}"}]}]}, timeout=300)
            if r.status_code != 200:
                print(f"{modelo}: {r.status_code} {r.text[:300]}")
                continue
            for c in r.json().get("candidates", []):
                for p in c.get("content", {}).get("parts", []):
                    d = p.get("inlineData") or p.get("inline_data")
                    if d and str(d.get("mimeType", d.get("mime_type", ""))).startswith("audio"):
                        out.write_bytes(base64.b64decode(d["data"]))
                        print(f"Música {nome} ({modelo}): {out.stat().st_size // 1024} KB")
                        return out
            print(f"{modelo}: resposta sem áudio")
        except Exception as e:
            print(f"{modelo} falhou: {str(e)[:200]}")
    return None
