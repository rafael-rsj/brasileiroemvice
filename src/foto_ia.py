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


# Padrão aprovado (lista dos pastéis, 02/12): o assunto GRANDE e nítido no meio/alto da foto e a parte de baixo
# escura e desfocada, onde entra o nosso texto. Vale para toda foto ilustrativa gerada daqui pra frente.
HERO = ("Hero shot, the main subject is huge and sharp, close-up from a low 30-degree angle, placed in the UPPER HALF of the frame "
        "(its center about 35% from the top) and filling about 65% of the image width; the lower 40% of the image is only a dark, "
        "softly blurred, empty surface with no objects (space for a headline)")
AMBIENTE = ("Professional editorial photography, shot on a full-frame camera with a 35mm lens, shallow depth of field, "
            "warm cinematic light, rich colors, crisp detail, realistic, dark moody background with soft bokeh. "
            "People only as distant blurred silhouettes, no recognizable faces. "
            "Absolutely NO text, NO letters, NO logos, NO watermark, NO brand names (instruments, bottles, clothes and signs are unbranded).")
COMIDA = re.compile(r"food|dish|pastel|pizza|burger|sushi|ramen|beer|drink|cocktail|coffee|cake|dessert|ice cream|"
                    r"barbecue|steak|meat|plate|bread|sandwich|wine|chopp|açaí|acai|taco|pasta|snack|breakfast|lunch|dinner", re.I)


def heroi(descricao: str) -> str:
    return descricao if "Hero shot" in descricao else f"{descricao.rstrip('. ')}. {HERO}"


LUZES = ["warm cinematic light, rich colors", "cool blue and magenta stage light with a hint of gold, vivid contrast",
         "emerald and teal light with warm highlights, rich colors", "soft golden hour daylight, fresh natural colors"]


def _luz(assunto: str) -> str:
    """Varia a luz da foto: em 28/12 a grade tinha 8 capas seguidas no mesmo laranja escuro. Cena de dia fica de dia."""
    from datetime import datetime
    if re.search(r"daylight|sunny|morning|afternoon|sunset|park|family|children|market|fair|lake|garden", assunto, re.I):
        return LUZES[3]
    return LUZES[datetime.now().toordinal() % 3]


def ilustrativa(assunto: str, proporcao: str = "4:5"):
    """Foto ilustrativa no padrão aprovado. Devolve (file-uri, crédito) ou (None, "")."""
    if not assunto:
        return None, ""
    estilo = ESTILO if COMIDA.search(assunto) else AMBIENTE.replace("warm cinematic light, rich colors", _luz(assunto))
    f = gerar(heroi(assunto), proporcao, estilo)
    return (f.resolve().as_uri(), "Imagem ilustrativa (IA)") if f else (None, "")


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
