"""Música do próprio Instagram no reel (Instagram Audio API, lançada em 2026).

A API só funciona com token do login do Facebook (graph.facebook.com), não com o token "IGAA" do login do Instagram.
O robô usa o token da Página (FB_PAGE_TOKEN), que precisa das permissões instagram_basic e instagram_content_publish.
Se algo falhar (permissão, música indisponível), o reel sai com a trilha própria, como sempre: nunca trava a postagem.
"""
import json
import os

import requests

API = "https://graph.facebook.com/v23.0"

# busca por clima do reel; sem busca, a API devolve as músicas em alta (o que mais ajuda no alcance)
BUSCAS = {"animada": ["funk", "pagode", "sertanejo", ""], "calma": ["mpb", "acoustic", "lofi", ""]}


def _ctx():
    """(token, id da conta do Instagram no lado do Facebook) ou erro."""
    from facebook import _page_token
    from news import load_cfg
    page = str(load_cfg().get("facebook_page_id") or "")
    tok = _page_token(page)
    r = requests.get(f"{API}/{page}", params={"fields": "instagram_business_account", "access_token": tok}, timeout=30).json()
    ig = (r.get("instagram_business_account") or {}).get("id") or os.environ.get("IG_USER_ID", "").strip()
    return tok, ig


def buscar(tok, ig, query="", n=15):
    p = {"audio_type": "music", "user_id": ig, "access_token": tok}
    if query:
        p["search_query"] = query
    r = requests.get(f"{API}/ig_audio", params=p, timeout=30).json()
    if "error" in r:
        raise RuntimeError(r["error"].get("message", r))
    return (r.get("data") or [])[:n]


def escolher(tok, ig, segundos, animada=True, seed=0):
    """Escolhe uma música em alta (ou do clima do reel) que dure pelo menos o vídeo."""
    buscas = BUSCAS["animada" if animada else "calma"]
    for q in [""] + buscas[seed % len(buscas):] + buscas[:seed % len(buscas)]:
        try:
            lista = [a for a in buscar(tok, ig, q) if (a.get("duration_in_ms") or 10 ** 9) >= segundos * 1000]
        except Exception as e:
            print("Busca de música falhou:", str(e)[:200])
            return None
        if lista:
            a = lista[seed % min(5, len(lista))]
            print(f"Música do Instagram: {a.get('title')} · {a.get('display_artist', '')} ({q or 'em alta'})")
            return a.get("audio_id") or a.get("id")
    return None


def post_reel_com_musica(path, caption, segundos, animada=True, seed=0, colab=None, thumb_offset=None, ai_generated=False):
    """Publica o reel pelo lado do Facebook com música do Instagram. Devolve o id ou None (aí o chamador usa o caminho normal)."""
    try:
        tok, ig = _ctx()
        audio = escolher(tok, ig, segundos, animada, seed)
        if not audio:
            return None
        kw = dict(media_type="REELS", upload_type="resumable", caption=caption, share_to_feed="true",
                  audio_configuration=json.dumps({"audio_id": str(audio), "audio_volume": 90, "video_volume": 1}),
                  access_token=tok)
        if thumb_offset:
            kw["thumb_offset"] = str(int(thumb_offset))
        if ai_generated:
            kw["is_ai_generated"] = "true"
        c = None
        if colab:
            r = requests.post(f"{API}/{ig}/media", data=dict(kw, collaborators=json.dumps([x.lstrip("@") for x in colab][:3])), timeout=60).json()
            c = r if "id" in r else None
        if c is None:
            c = requests.post(f"{API}/{ig}/media", data=kw, timeout=60).json()
        if "id" not in c:
            raise RuntimeError(c)
        data = open(path, "rb").read()
        uri = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/v23.0/{c['id']}"
        up = requests.post(uri, data=data, timeout=300, headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(len(data))})
        if not up.ok:
            raise RuntimeError(f"upload {up.status_code} {up.text[:300]}")
        import time
        for _ in range(60):
            st = requests.get(f"{API}/{c['id']}", params={"fields": "status_code,status", "access_token": tok}, timeout=30).json()
            if st.get("status_code") == "FINISHED":
                break
            if st.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(st)
            time.sleep(5)
        try:
            r = requests.post(f"{API}/{ig}/media_publish", data={"creation_id": c["id"], "access_token": tok}, timeout=90).json()
        except Exception as e:  # pode ter publicado mesmo sem resposta: não repito pelo outro caminho (evita reel duplicado)
            print("Publicação com música sem resposta, confiro depois no perfil:", str(e)[:200])
            return "sem-resposta"
        if "id" not in r:
            raise RuntimeError(r)
        return r["id"]
    except Exception as e:
        print("Reel com música do Instagram não deu, vai com a trilha própria:", str(e)[:300])
        return None


def teste():
    """Diagnóstico: mostra se o token tem acesso à biblioteca de músicas e o que a API devolve."""
    tok, ig = _ctx()
    print("Conta IG (lado Facebook):", ig)
    for q in ["", "funk", "sertanejo"]:
        for tipo in ("music", "original_sound"):
            p = {"audio_type": tipo, "user_id": ig, "access_token": tok}
            if q:
                p["search_query"] = q
            r = requests.get(f"{API}/ig_audio", params=p, timeout=30)
            print(f"[{tipo} | {q or 'em alta'}] HTTP {r.status_code}:", r.text[:700])
