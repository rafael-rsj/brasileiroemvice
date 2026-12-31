"""Cliente da API oficial do Instagram (Instagram API with Instagram Login)."""
import json
import os
import time

import requests


def _alt(legenda: str) -> str:
    """Texto alternativo da imagem: o começo da legenda, sem emoji nem hashtag, com a cidade."""
    import re
    t = re.sub(r"#\w+|[^\w\s.,:;!?%$()/ªº°'\"@+-]", " ", str(legenda or ""))
    t = re.sub(r"\s+", " ", t).strip()[:400]
    return f"{t} (Cascavel, Paraná)" if t else ""


class IG:
    alt = ""

    def __init__(self):
        try:
            from news import load_cfg
            self.local = str(load_cfg().get("local_instagram") or "")
        except Exception:
            self.local = ""
        self.token = os.environ["IG_ACCESS_TOKEN"].strip()
        self.user = os.environ["IG_USER_ID"].strip()
        # Token "IGAA..." = login do Instagram; "EAA..." = login unificado/usuário do sistema (Facebook Graph)
        host = "graph.instagram.com" if self.token.startswith("IG") else "graph.facebook.com"
        global API
        API = f"https://{host}/v23.0"

    def _descobre(self, data: dict) -> dict:
        """O que ajuda gente de Cascavel a achar o post (28/12): localização da cidade no post e texto alternativo na imagem.
        Story não aceita nenhum dos dois; item de carrossel só aceita o texto."""
        extra = {}
        if data.get("media_type") != "STORIES":
            if data.get("is_carousel_item") != "true" and self.local:
                extra["location_id"] = self.local
            if data.get("image_url") and (self.alt or data.get("caption")):
                extra["alt_text"] = (self.alt or _alt(data["caption"]))[:900]
        return extra

    def _post(self, path, **data):
        if path == f"{self.user}/media":
            extra = self._descobre(data)
            if extra:
                try:
                    return self._envia(path, **data, **extra)
                except Exception as e:  # a Meta recusou o local ou o texto: publica como antes, sem perder o post
                    print("Localização/descrição recusada, publico sem:", str(e)[:250])
                    if "location" in str(e).lower():
                        self.local = ""
        return self._envia(path, **data)

    def _envia(self, path, **data):
        data["access_token"] = self.token
        r = requests.post(f"{API}/{path}", data=data, timeout=60)
        if not r.ok:
            raise RuntimeError(f"IG {path}: {r.status_code} {r.text}")
        return r.json()

    def _get(self, path, **params):
        params["access_token"] = self.token
        r = requests.get(f"{API}/{path}", params=params, timeout=60)
        if not r.ok:
            raise RuntimeError(f"IG {path}: {r.status_code} {r.text}")
        return r.json()

    def _wait(self, container_id, tries=60):
        for _ in range(tries):
            st = self._get(container_id, fields="status_code,status")
            if st.get("status_code") == "FINISHED":
                return
            if st.get("status_code") in ("ERROR", "EXPIRED"):
                raise RuntimeError(f"container falhou: {st}")
            time.sleep(5)
        raise TimeoutError("container não ficou pronto")

    def _publish(self, container_id):
        self._wait(container_id)
        try:
            return self._post(f"{self.user}/media_publish", creation_id=container_id)["id"]
        except Exception as e:
            # às vezes a Meta publica e mesmo assim devolve erro ou estoura o tempo: pergunta antes de dar como perdido,
            # senão a nova tentativa publicaria duas vezes
            time.sleep(20)
            try:
                saiu = self._get(container_id, fields="status_code").get("status_code") == "PUBLISHED"
            except Exception:
                saiu = False
            if not saiu:
                raise
            print("A Meta devolveu erro, mas publicou:", str(e)[:150])
            return container_id

    def quota(self):
        return self._get(f"{self.user}/content_publishing_limit", fields="quota_usage,config")

    @staticmethod
    def _tags(marcar):
        """Marcação do estabelecimento na foto (canto de baixo da arte)."""
        return json.dumps([{"username": u, "x": 0.5, "y": 0.92} for u in (marcar or [])][:5])

    def _colab(self, colab, **kw):
        """Cria o container com convite de colaboração (post aparece no perfil do parceiro quando ele aceita).
        Se a Meta recusar (perfil privado, limite), cria sem o convite."""
        if colab:
            cs = [c.lstrip("@") for c in colab][:3]
            for tentativa in ([cs, cs[:1]] if len(cs) > 1 else [cs]):  # todos; se a Meta recusar, só o principal
                try:
                    return self._post(f"{self.user}/media", collaborators=json.dumps(tentativa), **kw)["id"]
                except Exception as e:
                    print("Convite de colaboração falhou com", tentativa, ":", str(e)[:200])
        return self._post(f"{self.user}/media", **kw)["id"]

    def post_image(self, image_url, caption, ai_generated=False, marcar=None, colab=None):
        extra = {"is_ai_generated": "true"} if ai_generated else {}
        if colab:
            kw = dict(image_url=image_url, caption=caption, **extra)
            if marcar:
                kw["user_tags"] = self._tags(marcar)
            try:
                return self._publish(self._colab(colab, **kw))
            except Exception as e:
                print("Post com colaboração falhou, sigo normal:", str(e)[:200])
        if marcar:
            try:
                c = self._post(f"{self.user}/media", image_url=image_url, caption=caption, user_tags=self._tags(marcar), **extra)["id"]
                return self._publish(c)
            except Exception as e:  # perfil errado/privado: publica sem a marcação na foto (o @ continua na legenda)
                print("Marcação na foto falhou, publico sem:", str(e)[:200])
        c = self._post(f"{self.user}/media", image_url=image_url, caption=caption, **extra)["id"]
        return self._publish(c)

    def post_carousel(self, image_urls, caption, ai_generated=False, marcar=None, colab=None):
        extra = {"is_ai_generated": "true"} if ai_generated else {}
        self.alt = _alt(caption)  # os itens do carrossel não levam legenda: o texto vai por aqui
        kids = []
        for i, u in enumerate(image_urls):
            kw = dict(image_url=u, is_carousel_item="true")  # rótulo de IA só vale no contêiner do carrossel
            if marcar and i == 0:
                try:
                    kids.append(self._post(f"{self.user}/media", user_tags=self._tags(marcar), **kw)["id"])
                    continue
                except Exception as e:
                    print("Marcação na foto falhou, sigo sem:", str(e)[:200])
            kids.append(self._post(f"{self.user}/media", **kw)["id"])
        c = self._colab(colab, media_type="CAROUSEL", children=",".join(kids), caption=caption, **extra)
        return self._publish(c)

    def post_reel(self, video_url, caption, cover_url=None, ai_generated=False):
        extra = {"is_ai_generated": "true"} if ai_generated else {}
        if cover_url:
            extra["cover_url"] = cover_url
        c = self._post(f"{self.user}/media", media_type="REELS", video_url=video_url,
                       caption=caption, share_to_feed="false", **extra)["id"]
        return self._publish(c)

    def post_reel_file(self, path, caption, ai_generated=False, colab=None, thumb_offset=None, musica=None, cover_url=None):
        """Publica um reel enviando o arquivo direto para a Meta (upload resumível, sem precisar de URL pública).
        musica={"segundos":..,"animada":..,"seed":..}: tenta antes com música da biblioteca do Instagram."""
        if musica:
            from ig_audio import post_reel_com_musica
            mid = post_reel_com_musica(path, caption, colab=colab, thumb_offset=thumb_offset, ai_generated=ai_generated, cover_url=cover_url, **musica)
            if mid:
                return mid
        import shutil
        import subprocess
        import time
        from pathlib import Path
        extra = {"is_ai_generated": "true"} if ai_generated else {}
        if cover_url:  # capa da grade feita por nós (foto + título): o perfil não fica amarelo
            extra["cover_url"] = cover_url
        elif thumb_offset:  # capa do reel = quadro com foto (o 1º quadro é só o fundo amarelo e deixa a grade toda amarela)
            extra["thumb_offset"] = str(int(thumb_offset))
        path = Path(path)
        erro = ""
        for tentativa in range(3):
            if tentativa == 1 and shutil.which("ffmpeg"):  # 2ª tentativa: reencoda no padrão que o Instagram engole
                ig = path.with_name(path.stem + "_ig.mp4")
                r0 = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-c:v", "libx264", "-preset", "medium",
                                     "-crf", "21", "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.1", "-r", "30",
                                     "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart", str(ig)])
                if r0.returncode == 0:
                    path = ig
            kw = dict(media_type="REELS", upload_type="resumable", caption=caption, share_to_feed="false", **extra)
            c = None
            if colab:  # convite de colaboração (aparece no perfil do parceiro quando ele aceita)
                try:
                    c = self._post(f"{self.user}/media", collaborators=json.dumps([x.lstrip("@") for x in colab][:3]), **kw)
                except Exception as e:
                    print("Convite de colaboração no reel falhou, sigo sem:", str(e)[:200])
            if c is None:
                c = self._post(f"{self.user}/media", **kw)
            data = path.read_bytes()
            uri = c.get("uri") or f"https://rupload.facebook.com/ig-api-upload/v23.0/{c['id']}"
            r = requests.post(uri, data=data, timeout=300, headers={
                "Authorization": f"OAuth {self.token}", "offset": "0", "file_size": str(len(data))})
            if r.ok:
                return self._publish(c["id"])
            erro = f"{r.status_code} {r.text}"
            print(f"Upload do reel falhou (tentativa {tentativa + 1}): {erro[:300]}")
            time.sleep(20)
        raise RuntimeError(f"upload do reel falhou: {erro}")

    def post_story(self, image_url):
        c = self._post(f"{self.user}/media", media_type="STORIES", image_url=image_url)["id"]
        return self._publish(c)

    # ---- comentários ----
    def recent_media(self, limit=10):
        return self._get(f"{self.user}/media", fields="id,caption,timestamp,like_count,comments_count,permalink", limit=limit)["data"]

    def comments(self, media_id):
        return self._get(f"{media_id}/comments", fields="id,text,username,timestamp,replies{username}")["data"]

    def comenta(self, media_id, text):
        """Comentário da própria página num post dela."""
        return self._post(f"{media_id}/comments", message=text)

    def reply(self, comment_id, text):
        return self._post(f"{comment_id}/replies", message=text)

    # ---- token ----
    def refresh_token(self):
        r = requests.get("https://graph.instagram.com/refresh_access_token",
                         params={"grant_type": "ig_refresh_token", "access_token": self.token}, timeout=30)
        r.raise_for_status()
        return r.json()["access_token"]
