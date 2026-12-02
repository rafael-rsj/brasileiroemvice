"""Foto ilustrativa gerada por IA (Gemini) quando não existe foto boa de verdade: prato, comida, ambiente.
Sempre sem texto, sem logo e sem pessoas reconhecíveis; o post leva o crédito minúsculo 'Imagem ilustrativa (IA)'.
A imagem fica salva em media/ia/ e é reaproveitada (não gera de novo o mesmo pedido)."""
import base64
import hashlib
import io
import os
import re
import time
from pathlib import Path

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
PASTA = ROOT / "media" / "ia"
API = "https://generativelanguage.googleapis.com/v1beta"
_MODELO = None

ESTILO = ("Professional editorial food photography, shot on a full-frame camera with a 50mm lens, shallow depth of field, "
          "warm cinematic light, rich appetizing colors, crisp detail, realistic textures, dark moody background with soft bokeh. "
          "Absolutely NO text, NO letters, NO logos, NO watermark, NO people, NO hands.")


def _modelo():
    global _MODELO
    if _MODELO:
        return _MODELO
    if os.environ.get("GEMINI_IMAGE_MODEL"):
        _MODELO = os.environ["GEMINI_IMAGE_MODEL"]
        return _MODELO
    r = requests.get(f"{API}/models", params={"pageSize": 1000}, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=30)
    r.raise_for_status()
    ms = [m["name"].split("/")[-1] for m in r.json().get("models", [])
          if "generateContent" in m.get("supportedGenerationMethods", []) and "image" in m["name"] and "imagen" not in m["name"]]

    def nota(n):
        v = re.search(r"gemini-(\d+(?:\.\d+)?)", n)
        return ("lite" not in n, float(v.group(1)) if v else 0, "pro" in n, "preview" not in n)
    _MODELO = sorted(ms, key=nota)[-1]
    print("Modelo de imagem:", _MODELO, "| disponíveis:", ms)
    return _MODELO


def gerar(descricao: str, proporcao: str = "4:5", estilo: str = ESTILO) -> Path | None:
    """Gera (ou reaproveita) a imagem e devolve o caminho do JPG, ou None se não deu."""
    if not os.environ.get("GEMINI_API_KEY"):
        return None
    chave = hashlib.sha1(f"{descricao}|{proporcao}|{estilo}".encode()).hexdigest()[:12]
    PASTA.mkdir(parents=True, exist_ok=True)
    out = PASTA / f"{chave}.jpg"
    if out.exists():
        return out
    body = {"contents": [{"role": "user", "parts": [{"text": f"{descricao}. {estilo}"}]}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": proporcao}}}
    try:
        modelo = _modelo()
        for tent in range(4):
            r = requests.post(f"{API}/models/{modelo}:generateContent", json=body,
                              headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=180)
            if r.status_code == 400 and "imageConfig" in r.text and "imageConfig" in body["generationConfig"]:
                body["generationConfig"].pop("imageConfig")
                continue
            if r.status_code in (429, 500, 503):
                print(f"Imagem IA: HTTP {r.status_code} (tentativa {tent + 1}):", r.text[:300])
                time.sleep(10 * (tent + 1))
                continue
            r.raise_for_status()
            for c in r.json().get("candidates", []):
                for p in c.get("content", {}).get("parts", []):
                    d = p.get("inline_data") or p.get("inlineData")
                    if d:
                        im = Image.open(io.BytesIO(base64.b64decode(d["data"]))).convert("RGB")
                        im.save(out, quality=92)
                        print("Imagem IA gerada:", out.name, im.size)
                        return out
            print("Imagem IA sem imagem na resposta:", r.text[:300])
            time.sleep(4)
        print("Imagem IA: desisti depois de 4 tentativas")
    except Exception as e:
        print("Imagem IA falhou:", str(e)[:300])
    return None
