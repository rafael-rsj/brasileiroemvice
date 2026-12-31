"""Robô do guizo (@guizocascavel) — o que acontece em Cascavel (PR).

  python src/main.py post      -> escolhe a melhor pauta, faz a arte (capa + detalhes + chamada) e publica
  python src/main.py agenda    -> carrossel "O que fazer em Cascavel" do fim de semana
  python src/main.py reel      -> transforma o último post em reel
  python src/main.py story     -> publica o próximo story da fila
  python src/main.py clima     -> story "Bom dia, Cascavel" com a previsão do dia
  python src/main.py comments  -> responde comentários novos
  python src/main.py fontes    -> testa todas as fontes (não publica nada)
  python src/main.py metricas  -> lê o resultado dos posts e mostra o que está funcionando
  python src/main.py demo      -> artes de exemplo em media/demo

DRY_RUN=1 gera tudo mas não publica (sobe só uma prévia em media/preview).
"""
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from news import collect, load_cfg, mark_seen, og_image  # noqa: E402
import fiscal  # noqa: E402
import revisor  # noqa: E402
from revisor import titulo_ruim  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "state" / "story_queue.json"
HISTORY = ROOT / "state" / "history.json"
REPLIED = ROOT / "state" / "replied.json"
AGENDAS = ROOT / "state" / "agendas.json"
SEEN = ROOT / "state" / "seen.json"
DRY = os.environ.get("DRY_RUN") == "1"
BRT = timezone(timedelta(hours=-3))
_REGISTRO = []
if DRY and __name__ == "__main__":  # no teste, o registro vai junto da prévia (media/preview/registro.txt)
    import builtins
    _print = builtins.print

    def print(*a, **k):  # noqa: A001
        _REGISTRO.append(" ".join(map(str, a)))
        _print(*a, **k)
    builtins.print = print
# rodada automática: horário do GitHub ou disparo do fiscal (que só chama o que ficou para trás)
AUTOMATICO = os.environ.get("GITHUB_EVENT_NAME") == "schedule" or os.environ.get("GUIZO_ORIGEM") == "fiscal"

CTAS = [  # uma linha só, sem fileira de emoji (fileira de emoji = cara de robô)
    "Viu algo acontecendo na cidade? Manda no direct e segue o @guizocascavel.",
    "Salva pra não esquecer e segue o @guizocascavel.",
    "Marca alguém de Cascavel que precisa ver isso e segue o @guizocascavel.",
]


def _load(p, default):
    return json.loads(p.read_text()) if p.exists() else default


def _save(p, data):
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False))


def _git(paths, msg):
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    subprocess.run(["git", "config", "user.name", "guizo-bot"], check=True)
    subprocess.run(["git", "config", "user.email", "bot@users.noreply.github.com"], check=True)
    paths = [x for x in paths if (ROOT / x).exists()]  # na 1ª vez a pasta state ainda não existe
    if not paths:
        return
    subprocess.run(["git", "add", *paths], check=True)
    subprocess.run(["git", "commit", "-m", msg], check=False)
    # o GitHub às vezes devolve erro 500 por alguns segundos (derrubou 2 rodadas em 05/12): tenta 4 vezes antes de desistir
    for tentativa in range(4):
        subprocess.run(["git", "pull", "--rebase"], check=False)
        if subprocess.run(["git", "push"], check=False).returncode == 0:
            return
        subprocess.run(["git", "rebase", "--abort"], check=False, capture_output=True)
        print(f"git push falhou (tentativa {tentativa + 1}/4); espero e tento de novo.")
        time.sleep(15 * (tentativa + 1))
    raise RuntimeError("git push falhou 4 vezes (GitHub fora do ar?)")


def _push(msg):
    """Sobe mídias e memória (o Instagram baixa a imagem por URL pública)."""
    if DRY:
        return
    _git(["media", "state"], msg)
    time.sleep(8)


def _preview(files, caption):
    if not os.environ.get("GITHUB_ACTIONS"):
        print("prévia local:", [str(f) for f in files])
        return
    prev = ROOT / "media" / "preview"
    shutil.rmtree(prev, ignore_errors=True)
    prev.mkdir(parents=True)
    for n, f in enumerate(files):
        shutil.copy(f, prev / (f"slide{n + 1}{f.suffix}"))
    (prev / "legenda.txt").write_text(caption, encoding="utf-8")
    (prev / "registro.txt").write_text("\n".join(_REGISTRO)[-12000:], encoding="utf-8")
    _git(["media/preview"], "prévia (teste)")


def _url(path: Path) -> str:
    repo = os.environ.get("GITHUB_REPOSITORY", "rafael-rsj/brasileiroemvice")
    return f"https://raw.githubusercontent.com/{repo}/main/{path.relative_to(ROOT).as_posix()}"


def _publicar(fn, arq, stamp, desfaz=None):
    """Publica; se a Meta recusar, tira do histórico o que foi anotado antes de publicar. Sem isso, o robô achava que o
    post tinha saído, não tentava de novo e ainda tratava o assunto como repetido."""
    try:
        return fn()
    except Exception:
        h = _load(arq, [])
        if h and h[-1].get("quando") == stamp:
            _save(arq, h[:-1])
        if desfaz:
            desfaz()
        _git(["state"], f"não publicou {stamp}: desfaz o histórico")
        raise


def _sem_paginas_ruins(files: list, evs: list, primeira: int, monta, minimo: int):
    """Revisa as páginas de evento (files[primeira:primeira+n]). Se alguma tem defeito grave, tira o evento e refaz a
    arte uma vez, porque a capa diz quantos eventos são. Devolve (arquivos, eventos)."""
    from writer import revisar_paginas
    n = min(len(evs), len(files) - primeira)
    so_foto = set()
    ruins = revisar_paginas(files[primeira:primeira + n], f"{datetime.now(BRT):%d/%m/%Y}", so_foto)
    trocar = [evs[i] for i in so_foto if revisor.confirmado(evs[i])]  # evento certo com cartaz errado: troca a foto
    for e in trocar:
        print("Troco a foto de:", e.get("nome"))
        e["img"], e["credito"] = None, ""
        e["sem_cartaz"] = True
    if trocar:
        _fotos(trocar, ia=len(trocar))
    bons = [e for i, e in enumerate(evs) if i not in ruins or e in trocar]
    if not ruins:
        return files, evs
    print("Páginas com defeito:", [f"{evs[i].get('nome')}: {m}" for i, m in ruins.items()])
    if len(bons) < minimo:  # quase tudo reprovado é mais provável ser exagero da revisão: avisa e segue
        _avisa("⚠️ A revisão apontou defeito em várias páginas da agenda, mas publiquei: " + "; ".join(ruins.values())[:300])
        return files, evs
    return monta(bons), bons


def _tags(cfg, extra):
    seen, out = set(), []
    for t in cfg["perfil"]["hashtags_fixas"] + [h if h.startswith("#") else "#" + h for h in extra]:
        if t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
    return " ".join(out[:6])  # poucas hashtags: muitas deixam cara de robô


def _stamp():
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")


def _quando(stamp):
    """Carimbo 'AAAAMMDD-HHMM' (gravado em UTC) -> datetime em Brasília. None se não der pra ler."""
    try:
        return datetime.strptime(str(stamp)[:13], "%Y%m%d-%H%M").replace(tzinfo=timezone.utc).astimezone(BRT)
    except Exception:
        return None


def _foi_hoje(stamp) -> bool:
    """O carimbo é do dia de HOJE em Brasília? (post das 21h30 tem carimbo UTC do dia seguinte: antes contava errado)"""
    q = _quando(stamp)
    return bool(q) and q.date() == datetime.now(BRT).date()


def _silencio() -> bool:
    """Regra do dono: nada publicado entre 0h e 7h. A rodada das 23h57 também não publica (sairia depois da meia-noite)."""
    a = datetime.now(BRT)
    return a.hour < 7 or (a.hour == 23 and a.minute >= 40)


FEED_FECHADO = ROOT / "state" / "feed_fechado.json"


def _feed_fechado() -> bool:
    """O Rafael disse que o último post do dia já saiu ("último de hoje"): o robô não publica mais nada no feed hoje."""
    return _load(FEED_FECHADO, {}).get("dia") == datetime.now(BRT).strftime("%Y-%m-%d")


def _ia_ok(data) -> bool:
    """Imagem de IA só em rolê, evento, novidade e post de conversa. Notícia de verdade (polícia, alerta, cidade, tempo) NUNCA."""
    return bool(data.get("tipo") in ("EVENTO", "NOVIDADE") or data.get("engajamento")) and not data.get("tema_tempo")


def _cena(data) -> str:
    """Descrição da foto ilustrativa do assunto. Sem 'busca_foto' (ex.: evento em destaque antigo), a IA descreve a cena."""
    if not data.get("busca_foto"):
        try:
            from writer import cena_evento
            data["busca_foto"] = cena_evento({"nome": plain_t(data.get("titulo", "")), "categoria": data.get("tipo", ""),
                                              "info": data.get("subtitulo", ""), "onde": data.get("onde", "")})
        except Exception as e:
            print("Cena da capa falhou:", str(e)[:120])
    return data.get("busca_foto") or ""


USO_IA = ROOT / "state" / "uso_ia.json"


def _fecha_uso():
    """Grava quanto de IA esta rodada gastou (tokens por tarefa). O relatório de segunda mostra onde o dinheiro vai."""
    try:
        import writer
        if writer.grava_uso(USO_IA) and not DRY:
            _git(["state"], "uso da IA")
    except Exception as e:
        print("Registro do uso da IA falhou:", str(e)[:150])


def _slot_do_diario(slot):
    """O plantão roda o dia inteiro: não entra no diário da grade (29/12: ficou "feito" às 10h46 e não olhou mais nada)."""
    return "" if slot == "plantao" else slot


PUBLICAM = ("clima", "post", "agenda", "destaque", "pronto", "story", "hoje", "semana", "reel", "lista", "combustivel", "plantao")


def _acesso_ok() -> bool:
    """O token do Instagram ainda vale? Se caiu (29/12), avisa o dono e nada é tentado: antes cada post falhava 3 vezes e era
    abandonado no dia. Quando volta, o fiscal chama o que ficou para trás. Outro erro qualquer não segura a rodada."""
    from instagram import IG
    arq = ROOT / "state" / "acesso.json"
    caiu = bool(_load(arq, {}).get("caiu"))
    try:
        ig = IG()
        ig._get(ig.user, fields="id")
        ok = True
    except Exception as e:
        ok = '"code":190' not in str(e).replace(" ", "")
        if not ok:
            _alerta_falha("acesso", e)
    if ok == caiu:  # mudou de estado
        _save(arq, {} if ok else {"caiu": datetime.now(BRT).isoformat(timespec="minutes")})
        _git(["state"], "acesso do Instagram voltou" if ok else "acesso do Instagram caiu")
    return ok


def _validade_token(hoje=None):
    """Quantos dias faltam pro token do Instagram vencer; avisa no Telegram com 10, 5, 3, 2 e 1 dia. O token é do tipo Facebook
    (60 dias) e não se renova sozinho: em 29/12 ele caiu de madrugada sem aviso. Guarda só a DATA, nunca o token."""
    from instagram import IG
    hoje = hoje or datetime.now(BRT).date()
    try:
        ig = IG()
        d = (ig._get("debug_token", input_token=ig.token).get("data") or {})
        datas = [int(d[k]) for k in ("expires_at", "data_access_expires_at") if d.get(k)]
    except Exception as e:  # a mensagem de erro pode trazer o endereço com o token: só o tipo vai pro registro
        print("Validade do token: não consegui ler", type(e).__name__)
        return None
    if not datas:
        return None
    vence = datetime.fromtimestamp(min(datas), BRT).date()
    dias = (vence - hoje).days
    _save(ROOT / "state" / "token.json", {"vence": vence.isoformat(), "conferido": hoje.isoformat()})
    print(f"Token do Instagram vale até {vence:%d/%m/%Y} ({dias} dias)")
    if dias in (10, 5, 3, 2, 1, 0):
        _avisa(f"🔑 O token do Instagram vence em {dias} dia(s), em {vence:%d/%m}. Gera um novo e troca o IG_ACCESS_TOKEN no GitHub antes disso, senão o guizo para de postar.")
    return dias


def _alerta_falha(cmd, erro):
    """Rodada quebrou: avisa no Telegram com a causa em português. Sem crédito na IA é o caso mais grave (o robô para
    de postar e ninguém percebe; aconteceu em 05/12). Um aviso por dia por tipo de erro, pra não virar spam."""
    txt = str(erro)
    if "credit balance is too low" in txt:
        chave = "sem-credito"
        msg = ("⛔ O guizo parou: acabaram os créditos da API da Anthropic (a IA que escolhe a pauta e escreve). Enquanto não "
               "recarregar, não sai post, plantão, agenda nem resposta de comentário. Recarrega em console.anthropic.com > Billing "
               "e, se quiser, liga a recarga automática lá.")
    elif "OAuthException" in txt and ('"code":190' in txt or '"code": 190' in txt):
        chave = "token-ig"
        msg = "⛔ O token do Instagram venceu ou foi revogado: o guizo não consegue publicar. Precisa gerar um token novo e trocar o secret IG_ACCESS_TOKEN."
    else:
        chave = f"{cmd}:{type(erro).__name__}"
        msg = f"⚠️ A rodada \"{cmd}\" do guizo falhou: {txt[:300]}"
    print("FALHA:", msg)
    if DRY:
        return
    try:
        arq = ROOT / "state" / "alertas.json"
        vistos = _load(arq, {})
        hoje = datetime.now(BRT).strftime("%Y-%m-%d")
        if vistos.get(chave) == hoje:
            return
        vistos[chave] = hoje
        _save(arq, vistos)
        _avisa(msg)
        _git(["state"], "alerta de falha")
    except Exception as e:
        print("Alerta de falha não saiu:", str(e)[:150])


def _avisa(texto):
    """Aviso curto pro Rafael no Telegram (falha, nota baixa, relatório). Nunca derruba o robô."""
    try:
        import radar
        if radar.tem_chat() and not DRY:
            radar.send(texto)
    except Exception as e:
        print("Aviso no Telegram falhou:", str(e)[:120])


MOTIVO = []  # por que a rodada não publicou (vai para o diário da grade e para o aviso no Telegram)


def _saidas() -> tuple:
    """Impressão digital do que já foi publicado. Se não muda durante a rodada, nada saiu."""
    marca = lambda arq: (len(_load(arq, [])), str((_load(arq, []) or [{}])[-1].get("quando")))
    return marca(HISTORY), marca(AGENDAS)


# ------------------------------------------------------------------ post
def _janela():
    """Até quantas horas atrás uma notícia ainda serve: o 1º post da manhã pega o que aconteceu desde as 19h de ontem
    (madrugada incluída); os outros horários só pegam as últimas 8 horas. O que foi, foi."""
    h = datetime.now(BRT).hour
    return (max(h + 5, 6), "primeiro post do dia (bom dia): vale o que aconteceu de ontem à noite, na madrugada e hoje cedo") \
        if h < 10 else (8, f"post das {h}h: vale o que aconteceu hoje, nas últimas horas")


def _postou_ha_pouco(minutos=50) -> bool:
    """O GitHub às vezes dispara um horário com 30-50 min de atraso: se já saiu post da grade agora há pouco, não repete."""
    hist = _load(HISTORY, [])
    if not hist:
        return False
    try:
        ult = datetime.strptime(hist[-1]["quando"], "%Y%m%d-%H%M").replace(tzinfo=timezone.utc)
    except Exception:
        return False
    return datetime.now(timezone.utc) - ult < timedelta(minutes=minutos)


def _cede_pra_fila(horas=2, agora=None, raiz=None, hist=None) -> str:
    """Post da fila marcado para as próximas 2 h (ou que saiu há menos de 2 h): a rodada automática cede a vez. Dois posts no feed em
    20 minutos roubam alcance um do outro (o destaque é 11h40 e a fila costuma sair 12h). Story e reel da fila não contam."""
    agora = agora or datetime.now(BRT)
    for quando, f in fiscal.fila(raiz or ROOT):
        d = _load(f, {})
        if quando.year > 2000 and d.get("slides") and quando.date() == agora.date() and quando <= agora + timedelta(hours=horas):
            return f"{d.get('titulo', f.stem)} ({quando:%H:%M})"
    hist = _load(HISTORY, []) if hist is None else hist
    ult = _quando(hist[-1].get("quando")) if hist else None
    if ult and hist[-1].get("capa") == "pronta" and timedelta(0) <= agora - ult < timedelta(hours=horas):
        return f"{plain_t(hist[-1].get('titulo', ''))} (já saiu)"
    return ""


def _titulos_da_fila(dias=10, agora=None, raiz=None) -> list[str]:
    """Títulos da fila de hoje e dos próximos dias: a IA não escolhe o mesmo assunto que já está agendado.
    28/12: saiu um post de falta de água às 8h30 com a mesma foto de outro marcado para as 12h30."""
    agora = agora or datetime.now(BRT)
    out = []
    for quando, f in fiscal.fila(raiz or ROOT):
        d = _load(f, {})
        if quando.year > 2000 and quando <= agora + timedelta(days=dias) and (d.get("slides") or d.get("so_reel")):
            out.append(str(d.get("titulo", "")))
    return out[:14]


def _proporcao(url) -> float:
    """largura/altura da imagem (1.0 = quadrada, 0.8 = feed 4:5)."""
    try:
        import io
        import requests
        from PIL import Image
        w, h = Image.open(io.BytesIO(requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"}).content)).size
        return w / h
    except Exception:
        return 1.0


def plain_t(t):
    return (t or "").replace("*", "")


def _foto_grande(url: str) -> str:
    """Troca a miniatura pela versão grande quando o site oferece (ex.: Sympla usa -xs/-md/-lg no nome)."""
    return re.sub(r"(images\.sympla\.com\.br/[^/?]+?)-(xs|sm|md|lg)(\.\w+)", r"\1\3", url or "")


def _foto_pequena(url) -> bool:
    """Foto pequena (menos de 720 px) ou muito deitada (banner): a arte mostra a foto INTEIRA, sem cortar nem esticar,
    sobre o fundo desfocado dela mesma. Só foto boa e no formato certo vai de tela cheia."""
    try:
        import io

        import requests
        from PIL import Image
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
        w, h = Image.open(io.BytesIO(r.content)).size
        print(f"Foto {w}x{h}")
        if w < 480 or h < 360:
            return "ruim"  # pixelada: melhor capa só de texto do que foto ruim
        return "split" if w / h > 1.2 else "cheia"
    except Exception as e:
        print("Não deu para medir a foto:", e)
        return False


def _baixa_foto(url):
    """Baixa a foto e devolve (jpeg reduzido para a IA ver, largura, altura) ou None."""
    try:
        import io
        import requests
        from PIL import Image
        if str(url).startswith("file://"):  # foto gerada aqui (IA)
            from urllib.parse import unquote, urlparse
            im = Image.open(unquote(urlparse(url).path))
        else:
            r = requests.get(url, timeout=25, headers={"User-Agent": "Mozilla/5.0", "Referer": url})
            im = Image.open(io.BytesIO(r.content))
        w, h = im.size
        im = im.convert("RGB")
        im.thumbnail((640, 640))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=80)
        return buf.getvalue(), w, h
    except Exception as e:
        print("Foto não abriu:", str(url)[:80], str(e)[:80])
        return None


def _registra_qualidade(data, rev, stamp, capa="", tentativas=None):
    """Histórico das notas do portão de qualidade (state/qualidade.json): base do aprendizado e do relatório semanal."""
    try:
        q = _load(ROOT / "state" / "qualidade.json", [])
        q.append({"quando": stamp, "titulo": plain_t(data.get("titulo", "")), "tipo": data.get("tipo"), "ia": bool(data.get("ia")),
                  "layout": data.get("foto_layout"), "capa": capa, "variante": data.get("variante"),
                  "tentativas": tentativas or [], "nota": rev.get("nota"), "problemas": rev.get("problemas", [])})
        _save(ROOT / "state" / "qualidade.json", q[-500:])
    except Exception as e:
        print("Registro de qualidade falhou:", e)


def _escolhe_foto(data, hist):
    """Junta as fotos candidatas (foto enviada, foto do lugar/evento, fotos da matéria, Wikimedia), descarta as
    pequenas e repetidas, e a IA escolhe a melhor e diz onde está o assunto (foco do recorte).
    Define data["foto_layout"] e data["foco"]. Devolve (img, crédito) ou (None, "")."""
    from news import article_images, og_image
    cands = []

    def add(u, c):
        if u and u not in [x[0] for x in cands]:
            cands.append((_foto_grande(u), c))

    if data.get("img"):  # foto que o dono da página mandou: manda ela e pronto
        add(data["img"], data.get("credito", ""))
    else:
        for u in data["used"]:
            src = u.get("source", "")
            if u.get("img"):  # arte/foto original do estabelecimento (radar/pauta)
                add(u["img"], f"Foto: divulgação/{src}")
            if u.get("link"):
                add(og_image(u["link"]), f"Foto: {src}")
                for x in article_images(u["link"], 3):
                    add(x, f"Foto: {src}")
            if len(cands) >= 6:
                break
        if data.get("foto_especie"):  # bicho/planta: foto livre do Wikimedia, com crédito
            from news import wiki_photo
            w = wiki_photo(data["foto_especie"])
            if not w[0]:
                w = wiki_photo(data["foto_especie"].split()[0])
            add(*w)
    # foto ilustrativa de banco só para assunto genérico da cidade; NUNCA para evento, show, novidade ou pauta
    generico = data["tipo"] in ("CIDADE", "CLIMA") and not any(u.get("pauta") for u in data["used"]) and not data.get("perfil_instagram")
    tempo_txt = " ".join(str(data.get(k, "")) for k in ("titulo", "subtitulo", "slide2_texto"))
    if data.get("tema_tempo") and not data.get("img"):
        # notícia de chuva/temporal: foto genérica de temporal com crédito "ilustrativa" (capa + slides 2 e 3)
        from news import fotos_tempo
        extras = fotos_tempo(tempo_txt, 3)
        if not cands and extras:
            add(*extras[0])
        data["fotos_extra"] = [f for f in extras if f[0] not in [c[0] for c in cands]][-2:]
    # notícia séria sem foto própria (cratera, acidente, incêndio, alagamento...): foto ILUSTRATIVA do mesmo tipo de coisa,
    # com crédito "Foto ilustrativa". Capa só de texto em notícia assim não para ninguém no feed.
    ilustravel = not data.get("img")  # foto em TUDO: sem foto própria, vai uma ilustrativa do assunto (crédito minúsculo)
    # rolê, comida, evento e novidade: foto IA no padrão aprovado (assunto grande, base escura pro texto).
    # Notícia de verdade (polícia, alerta, cidade, tempo) NUNCA leva imagem de IA: lá vai foto real de banco.
    ia_ok = _ia_ok(data)
    if not cands and ilustravel and ia_ok:
        for f in _foto_do_lugar(data, len(hist)):
            add(*f)
    if not cands and ilustravel and ia_ok and _cena(data):
        from foto_ia import ilustrativa
        add(*ilustrativa(data["busca_foto"]))
    if not cands and ilustravel and not ia_ok:
        from news import banco_fotos  # nosso banco de fotos reais (viatura, torneira, obra, Cascavel...)
        doBanco = banco_fotos(plain_t(data["titulo"]) + " " + str(data.get("subtitulo", ""))) or banco_fotos(str(data.get("slide2_texto", "")))
        for f in doBanco[len(hist) % max(1, len(doBanco)):] + doBanco[:len(hist) % max(1, len(doBanco))]:
            add(*f)
    if not cands and ilustravel and data.get("busca_foto"):
        from news import stock_photos
        for f in stock_photos(data["busca_foto"], 5):  # a IA escolhe a melhor entre as candidatas (ou nenhuma)
            add(*f)
    elif not cands and generico and len(hist) % 2 == 0:
        from news import stock_photo
        add(*stock_photo(data.get("busca_foto", "")))
    boas, vistas = [], set()
    for u, c in cands[:7]:
        b = _baixa_foto(u)
        if not b:
            continue
        jpg, w, h = b
        if w < 480 or h < 360:
            print(f"Foto pequena demais ({w}x{h}), descartada")
            continue
        assin = (w, h, len(jpg) // 2000)
        if assin in vistas:  # mesma foto em tamanhos/endereços diferentes
            continue
        vistas.add(assin)
        if not data.get("img") and (antes := revisor.ja_usada(jpg)):
            print(f"Foto já foi capa de '{antes}' nos últimos dias, descartada")
            continue
        boas.append({"url": u, "credit": c, "bytes": jpg, "w": w, "h": h})
    if not boas:
        return None, ""
    from writer import escolher_foto
    if data.get("img"):
        esc = {"i": 0, "foco": data.get("foco", "50% 40%"), "cartaz": False}
    else:
        esc = escolher_foto(boas, plain_t(data["titulo"]), data.get("slide2_texto") or data.get("legenda", ""))
    if not esc:
        print("Nenhuma foto combina com a notícia: capa de texto.")
        return None, ""
    f = boas[esc["i"]]
    img, credit, w, h = f["url"], f["credit"], f["w"], f["h"]
    data["foco"] = data.get("foco") or esc.get("foco", "50% 40%")
    print(f"Foto escolhida {esc['i'] + 1}/{len(boas)}: {w}x{h} {credit}")
    # cartaz/arte tem texto: mostra inteiro; foto de verdade ocupa a capa (deitada vai em cima, título embaixo)
    if not esc.get("cartaz") and str(credit).lower().startswith("foto: divulgação"):  # arte de perfil: confere se é cartaz com texto (28/12: open bar)
        from writer import foto_tem_texto
        esc["cartaz"] = foto_tem_texto(f["bytes"]) is not False  # na dúvida, trata como cartaz
    arte = esc.get("cartaz") or str(credit).lower().startswith("arte") or w < 700  # foto real do lugar, nítida, fica na capa (a Casinha do Papai Noel virou chalé europeu de IA)
    if arte:
        data["foto_layout"] = "arte" if w >= 900 and 0.75 <= w / h <= 1.05 else "contida"
    else:
        data["foto_layout"] = "split" if w / h > 1.2 else "cheia"
    # cartaz do evento que o robô achou sozinho também não vira capa (nota 4 no Feijuca Pagoday, 04/12): vai pro slide 2.
    # Só fica de capa o cartaz que o Rafael mandou de propósito (pronto.json com "img").
    cartaz_auto = data["foto_layout"] == "arte" and ia_ok and (data.get("auto") or not data.get("img"))
    if (data["foto_layout"] == "contida" or cartaz_auto) and (data.get("busca_foto") or (ia_ok and _cena(data))):
        # cartaz pequeno/fora do formato fica fraco na capa: a capa vira foto bonita do assunto ocupando tudo,
        # com o nosso título por cima (estilo do post do Planeta Park), e o cartaz vai pro slide 2
        # lugar de Cascavel que temos em foto (Zoo, Lago, Teatro...): nunca IA, que inventa outro lugar (prévia de 31/12)
        fotos = [f for f in _foto_do_lugar(data, len(hist)) if (b := _baixa_foto(f[0])) and not revisor.ja_usada(b[0])][:1]
        if ia_ok and not fotos:
            from foto_ia import ilustrativa
            fotos = [f for f in [ilustrativa(data["busca_foto"])] if f[0]]
        if not fotos:
            from news import stock_photos
            fotos = [f for f in stock_photos(data["busca_foto"], 3) if _baixa_foto(f[0])]
        if fotos:
            if esc.get("cartaz"):  # cartaz aparece inteiro no slide 2; quadro de vídeo com gente cortada, não (26 e 27/12)
                data["fotos_extra"] = [(img, credit)] + list(data.get("fotos_extra") or [])
                data["slide2_inteira"] = True
            data["foto_layout"], data["foco"] = "cheia", "50% 50%"
            img, credit = fotos[0]
            print("Cartaz vai pro slide 2;" if esc.get("cartaz") else "Foto do perfil não serve (pequena, sem cartaz);", "capa com foto ilustrativa:", data["busca_foto"])
    data["ia"] = str(credit).endswith("(IA)")
    print("Enquadramento:", data["foto_layout"], "foco", data["foco"], "| IA" if data["ia"] else "")
    return img, credit


def _foto_do_lugar(data, vez=0) -> list:
    """Fotos reais do lugar de Cascavel que o post cita (config/banco_fotos.yaml, temas "real"), começando por uma diferente a cada vez."""
    from news import banco_fotos
    fs = banco_fotos(f"{plain_t(data.get('titulo', ''))} {data.get('onde', '')}", so_lugar=True)
    k = vez % len(fs) if fs else 0
    return fs[k:] + fs[:k]


VAZIAS = {"casc", "vira", "reve", "rock", "hoje", "aman", "show", "fest", "even", "para", "como", "pela", "este", "esta", "grat", "grát", "graç", "grac", "come", "tem", "dias", "mais", "cida", "neste", "nest", "nest", "sema", "janei", "jane", "deze", "feve", "sába", "saba", "domi", "sext", "quin", "quar", "terç", "terc", "segu"}


def _assunto_repetido(titulo, hist, dias=21, agora=None) -> str:
    """Título do feed dos últimos `dias` que fala da mesma coisa ("Férias no zoológico é de graça" x "Férias no Zoo começa nesta
    terça"), ou ''. Fato novo do mesmo assunto (cancelou, adiou, último dia) passa."""
    import unicodedata
    def chave(t):
        t = unicodedata.normalize("NFKD", plain_t(t).lower()).encode("ascii", "ignore").decode()
        return {w[:3] if w.startswith("zoo") else w[:5] for w in re.findall(r"[a-z0-9]{3,}", t) if w[:4] not in VAZIAS and w not in ("dos", "das", "que", "com", "pra", "por", "uma")}
    if re.search(r"cancel|adiad|[uú]ltim|remarc|mud(a|ou)|volta", titulo, re.I):
        return ""
    limite = (agora or datetime.now(BRT)) - timedelta(days=dias)
    a = chave(titulo)
    for h in reversed(hist):
        q = _quando(h.get("quando"))
        if not q or q < limite:
            continue
        b = chave(h.get("titulo", ""))
        if len(a & b) >= 2 and len(a & b) >= .6 * min(len(a), len(b)):
            return plain_t(h["titulo"])
    return ""


def _musica_ig(video, animada=True, seed=0):
    """Pede música da biblioteca do Instagram pro reel (config musica_instagram). Sem permissão, segue com a trilha própria."""
    if not load_cfg().get("musica_instagram", True):
        return None
    seg = 30.0
    try:
        import shutil
        import subprocess
        if shutil.which("ffprobe"):
            seg = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                                       capture_output=True, text=True).stdout.strip())
    except Exception:
        pass
    return {"segundos": seg, "animada": animada, "seed": seed}


def _capa_reel(titulo, stamp, img=None, credit="", selo="", periodo="", eventos=None, vez=0):
    """Capa do reel que aparece na grade do perfil: foto + título no nosso layout (nunca quadro amarelo).
    Sem foto ainda: usa a do último reel renderizado. Devolve a URL pública ou None."""
    try:
        import art
        from reel import LAST_CAPA
        if not img and LAST_CAPA.get("path"):
            img, credit = Path(LAST_CAPA["path"]).as_uri(), LAST_CAPA.get("credit", "")
        if not img:
            return None
        d = {"titulo": titulo, "tipo": "EVENTO", "selo": selo, "quando": periodo, "foto_layout": "cheia",
             "foco": LAST_CAPA.get("foco") or "50% 45%"}
        pg = art.cover_photo(d, img, credit, h=1920)
        # grade variada: os reels de agenda alternam 3 capas (foto cheia, mosaico de 3 rolês, lista com os nomes)
        com_foto = [e for e in eventos or [] if e.get("img")]
        if vez % 3 == 1 and len(com_foto) >= 3:
            pg = art.capa_reel_mosaico(titulo, periodo, eventos)
        elif vez % 3 == 2 and len(eventos or []) >= 3:
            pg = art.capa_reel_lista(titulo, periodo, eventos, img, credit)
        out = art.shoot([pg], ROOT / "media" / stamp[:6] / f"{stamp}-capa-reel", "capa", h=1920)[0]
        if DRY:
            return str(out)
        _git(["media"], f"capa do reel {stamp}")
        time.sleep(8)
        return _url(out)
    except Exception as e:
        print("Capa do reel falhou, vai o quadro do vídeo:", str(e)[:200])
        return None


LIMITE_FEED = 3  # posts no feed por dia (31/12: 4 -> 3; mediana de alcance 94 com 1 por dia, 81 com 3, 69 com 4 e 29 com 5) (urgente do plantão e promo enviada pelo dono passam, mas contam)


def _posts_hoje(hist=None):
    n = sum(1 for h in (hist if hist is not None else _load(HISTORY, [])) if _foi_hoje(h.get("quando")))
    n += sum(1 for h in _load(AGENDAS, []) if _foi_hoje(h.get("quando")) and h.get("modo") in ("fds", "lista", "combustivel", "chuva", "alerta"))
    return n


def _dia_cheio(hist=None, agora=None) -> bool:
    """Teto do dia contando também o que está marcado para mais tarde (fila e agenda de quinta). Só vale para a rodada automática
    de notícia comum e destaque: aviso urgente, alerta do Inmet e o que a pessoa manda na mão continuam passando.
    31/12: o teto contava só o que já tinha saído; com três marcados, o dia podia fechar com cinco posts."""
    agora = agora or datetime.now(BRT)
    n = _posts_hoje(hist)
    if AUTOMATICO:
        n += _fila_de_hoje(agora)
        if agora.weekday() == 3 and agora.hour < 21 and fiscal.diario(ROOT, agora).get("agenda", {}).get("situacao") != "feito":
            n += 1
    return n >= LIMITE_FEED


_PARADA = set("a o e de da do das dos em no na nos nas com sem pra para por que um uma tem faz hoje amanha amanhã sabado sábado domingo "
              "sexta cascavel the and ao aos as os é".split())


def _palavras(t: str) -> list[str]:
    import unicodedata
    t = unicodedata.normalize("NFKD", t.replace("*", "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return [w for w in re.findall(r"[a-z0-9]+", t) if w not in _PARADA and (len(w) >= 3 or w.isdigit())]


def _repetido(titulo: str, hist: list, dias: int = 10) -> str:
    """Título de um post dos últimos `dias` que fala do MESMO assunto (ex.: "Zoo de Cascavel faz 48 anos com entrada grátis"
    x "Zoológico de Cascavel faz 48 anos", 12/12). Compara palavras-chave, aceitando abreviação (zoo ~ zoológico)."""
    a = _palavras(titulo)
    if len(a) < 2:
        return ""
    limite = datetime.now(BRT) - timedelta(days=dias)
    for h in reversed(hist):
        q = _quando(h.get("quando"))
        if q and q < limite:
            break
        b = _palavras(h.get("titulo", ""))
        if len(b) < 2:
            continue
        iguais = sum(1 for x in a if any(x == y or (min(len(x), len(y)) >= 3 and (x.startswith(y) or y.startswith(x))) for y in b))
        if iguais >= 3 and iguais / min(len(a), len(b)) >= 0.6:
            return h.get("titulo", "")
    return ""


def _radar_sobre(data: dict) -> list:
    """O que o radar guardou do post da própria casa sobre este evento (data, hora, preço e o trecho original)."""
    pal = lambda t: {w for w in _palavras(str(t)) if len(w) >= 4}
    alvo = pal(plain_t(data.get("titulo", "")))
    evs = _load(ROOT / "state" / "eventos_auto.json", {}).get("eventos", [])
    achados = [e for e in evs if len(pal(e.get("nome")) & alvo) >= min(2, max(1, len(pal(e.get("nome")))))]
    return ["Post da própria casa: " + " · ".join(f"{k}: {e[k]}" for k in ("nome", "data", "ate", "hora", "onde", "preco", "info", "evidencia") if e.get(k)) for e in achados[:4]]


def _completa_evento(data: dict, extra: dict):
    """Todo post de evento responde: o que é, de quando até quando, horário e entrada (pedido do Rafael, 26/12: o do
    Show Rural 2027 saiu só com o número de expositores)."""
    vago = re.compile(r"[^.!?\n]*(mais detalhes em breve|em breve mais detalhes|mais informações em breve)[^.!?\n]*[.!?]?", re.I)
    for k in ("legenda", "slide2_texto"):
        if data.get(k):
            data[k] = re.sub(r"\n{3,}", "\n\n", vago.sub("", data[k])).strip()
    if data.get("tipo") not in ("EVENTO", "NOVIDADE") or not extra:
        return
    quando, entrada, oque = (str(extra.get(k) or "").strip() for k in ("quando", "entrada", "o_que_e"))
    if quando:
        data["quando"] = quando
    leg = data.get("legenda", "")
    blocos = leg.split("\n\n", 1)
    novo = []
    if oque and oque[:40].lower() not in leg.lower():
        novo.append(oque)
    ficha = []
    if quando and "🗓" not in leg:
        ficha.append(f"🗓 {quando[0].upper() + quando[1:]}")
    if entrada and "🎟" not in leg:
        ficha.append(f"🎟 Entrada: {entrada}")
    if ficha:
        novo.append("\n".join(ficha))
    if novo:
        data["legenda"] = "\n\n".join([blocos[0], *novo] + blocos[1:])


def _ja_agendado(titulo: str) -> str:
    """O assunto já tem post feito à mão na fila dos próximos 10 dias? No teste de 31/12 o robô ia soltar o concurso dois dias antes
    do post da fila, e com 17 vagas (o site oficial diz 10): o da fila foi conferido, o automático não."""
    agora = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    return _repetido(titulo, [{"titulo": t, "quando": agora} for t in _titulos_da_fila()])


def _outra_pauta(motivo: str, itens_forcados, urgente):
    """A pauta escolhida foi barrada: em vez de deixar o horário vazio, tenta UMA vez com outra."""
    print("Pauta barrada:", motivo)
    MOTIVO.append(f"pauta barrada ({motivo})")
    if itens_forcados or urgente or DRY or os.environ.get("GUIZO_SEGUNDA"):
        return
    os.environ["GUIZO_SEGUNDA"] = "1"
    print("Tento outra pauta para este horário.")
    cmd_post()


def cmd_post(itens_forcados=None, urgente=None, pronto=None):
    import art
    from writer import pick_and_write, engajamento
    cfg = load_cfg()
    hist = _load(HISTORY, [])
    horas, momento = _janela()
    if not pronto and fiscal.propaganda(ROOT)[0]:
        momento += ". ATENÇÃO: o feed acabou de divulgar um negócio. Agora só notícia, aviso ou serviço pra cidade: nada de promoção, loja, cardápio ou casa específica"
    if not itens_forcados and not pronto and _postou_ha_pouco() and AUTOMATICO:
        print("Já saiu post agora há pouco (horário atrasado do GitHub): não repito.")
        return
    if AUTOMATICO and not itens_forcados and not pronto and not urgente and (vez := _cede_pra_fila()):
        print("A fila tem post perto deste horário, cedo a vez:", vez)
        return
    agora = datetime.now(BRT)
    if not itens_forcados and not pronto and not urgente and agora.weekday() == 2 and agora.hour >= 16 and _lista_pendente():
        return cmd_lista()
    if not itens_forcados and not pronto and not urgente and agora.weekday() in (1, 2, 4) and agora.hour >= 16 and _combustivel_pendente():  # terça; se a fila ocupou a terça, quarta ou sexta
        if cmd_combustivel():  # terça 17:20: gasolina mais barata da semana (se a ANP não soltou ainda, vai post normal)
            return
    if not itens_forcados and not pronto and not urgente and os.environ.get("GUIZO_ORIGEM") != "teste":
        try:
            if cmd_alerta():  # alerta laranja ou vermelho do Inmet para hoje vem antes de tudo
                return
        except Exception as e:
            print("Alerta do Inmet falhou, sigo com o post normal:", str(e)[:200])
    if not itens_forcados and not pronto and not urgente and agora.hour < 10 and os.environ.get("GUIZO_ORIGEM") != "teste" and _chuva_pendente():
        try:
            if cmd_chuva():  # semana de chuva forte: post autoral com os números (no máximo 1 por semana)
                return
        except Exception as e:
            print("Post da chuva falhou, sigo com o post normal:", str(e)[:200])
    if not urgente and not pronto and _dia_cheio(hist, agora):
        print(f"Já saíram ou estão marcados {LIMITE_FEED} posts no feed hoje: o resto fica para os stories/amanhã.")
        return
    items = itens_forcados or ([] if pronto else collect(max_age_h=horas))
    pfile = ROOT / "config" / "pautas.yaml"  # pautas que o dono da página quer ver postadas primeiro
    if pfile.exists() and not itens_forcados:
        import yaml
        feitas = {h.get("pauta") for h in hist}
        for pa in yaml.safe_load(pfile.read_text(encoding="utf-8")) or []:
            dia = re.search(r"(20\d{6})", str(pa.get("id", "")))  # pauta do radar vale 3 dias ("Hoje tem Chapeludo" de 28/11 ainda estava aqui)
            if dia and (datetime.now(BRT).replace(tzinfo=None) - datetime.strptime(dia.group(1), "%Y%m%d")).days > 3:
                continue
            if pa.get("id") not in feitas:
                items.insert(0, {"key": f"pauta-{pa['id']}", "title": pa["titulo"], "summary": pa.get("resumo", ""),
                                 "link": pa.get("link", ""), "source": pa.get("fonte", "guizo"), "trusted": True, "pauta": pa["id"],
                                 "img": pa.get("img")})
                break
    circulou = []
    if not itens_forcados and not pronto:
        from news import ja_circulou
        circulou = ja_circulou()
        print(f"{len(circulou)} assuntos que já circularam")
    data = pronto or pick_and_write(items, [] if urgente == "atualizacao" else [h["titulo"] for h in hist][-17:] + _titulos_da_fila(), momento, circulou)
    if data and (not pronto or data.get("auto")) and urgente != "atualizacao":
        igual = _repetido(data.get("titulo", ""), hist)
        if igual:
            print(f"Assunto repetido: '{data.get('titulo')}' já saiu como '{igual}'. Não publico de novo.")
            if data.get("used"):
                mark_seen([i["key"] for i in data["used"] if i.get("key")])
            return _outra_pauta("assunto repetido", itens_forcados, urgente)
        if not urgente and (marcado := _ja_agendado(data.get("titulo", ""))):
            print(f"Já está na fila: '{data.get('titulo')}' é o mesmo assunto de '{marcado}'.")
            if data.get("used"):
                mark_seen([i["key"] for i in data["used"] if i.get("key")])
            return _outra_pauta("já está na fila", itens_forcados, urgente)
        defeito = titulo_ruim(data.get("titulo", ""))
        if defeito:
            print(f"Título com defeito ({defeito}): {data.get('titulo')!r}")
            if data.get("used"):
                mark_seen([i["key"] for i in data["used"] if i.get("key")])
            return _outra_pauta(defeito, itens_forcados, urgente)
    if data and urgente:
        data["urgente"] = urgente
    if data and not pronto and not data.get("engajamento") and data.get("used"):
        # lê a matéria inteira: o carrossel sai com bairros, números e serviço, não só o resumo
        from news import article_text
        from writer import aprofundar
        textos = [u.get("texto") or article_text(u["link"]) for u in data["used"][:3] if u.get("link")]
        extra = aprofundar(data, textos)
        ev = data.get("tipo") in ("EVENTO", "NOVIDADE")
        falta = (ev and not (extra.get("quando") or data.get("quando"))) or not extra
        if falta and not urgente:  # a matéria não abriu ou não diz o básico: procura outras sobre o mesmo assunto
            from news import materias_sobre
            outras = materias_sobre(plain_t(data.get("titulo", "")))
            print("Faltou o básico; outras matérias lidas:", len(outras))
            if outras:
                extra = aprofundar(data, textos + outras) or extra
        _completa_evento(data, extra)
        if data.get("tipo") == "EVENTO" and not data.get("quando"):
            print("Evento sem data em nenhuma fonte: não publico (regra do Rafael, 26/12).")
            mark_seen([i["key"] for i in data["used"]])
            return _outra_pauta("evento sem data", itens_forcados, urgente)
        for k in ("slide2_texto", "cartoes", "bairros", "numeros", "servico_titulo", "servico"):
            if extra.get(k):
                data[k] = extra[k]
        if extra.get("legenda_extra") and data.get("legenda"):
            partes = data["legenda"].split("\n\n", 1)
            data["legenda"] = partes[0] + "\n\n" + extra["legenda_extra"] + ("\n\n" + partes[1] if len(partes) > 1 else "")
        # notícia vaga não sai (manual: "a pessoa lê e pensa: e daí?"). Foi o caso de "Queda de postes corta a água" (06/12):
        # sem bairro, sem número, sem o que fazer, só "mais detalhes em breve".
        concreto = extra.get("bairros") or extra.get("numeros") or extra.get("servico")
        texto = f"{data.get('legenda', '')} {data.get('slide2_texto', '')}".lower()
        if data.get("tipo") in ("ALERTA", "POLICIA", "CIDADE") and not concreto and re.search(r"mais detalhes em breve|ainda não (há|se sabe|foi divulgad)", texto):
            print("Notícia vaga (sem bairro, número nem serviço): não publico. Se sair matéria com detalhe, entra na próxima rodada.")
            mark_seen([i["key"] for i in data["used"]])
            return _outra_pauta("notícia vaga", itens_forcados, urgente)
    if not data and not itens_forcados and not pronto and not urgente and not DRY:
        f = _reserva()
        if f:
            print("Sem notícia boa: sai um post útil da reserva:", f.name)
            mark_seen([i["key"] for i in items])
            return cmd_pronto(f)
    if (not data and not itens_forcados and not pronto and cfg.get("post_conversa", False)
            and not any(h.get("engajamento") and _foi_hoje(h.get("quando")) for h in hist)):
        # sem notícia fresca que preste: post de conversa (debate, POV, complete a frase), no máximo 1 por dia
        data = engajamento([h["titulo"] for h in hist], momento)
        if data:
            data["engajamento"] = True
            print("Sem notícia nova boa: post de engajamento.")
    if not data:
        print("Nada bom para postar agora.")
        import writer
        MOTIVO.append(f"{len(items)} notícias novas lidas e nenhuma serviu" + (f": {writer.PULOU[0]}" if writer.PULOU[0] else ""))
        mark_seen([i["key"] for i in items])
        # dia fraco no feed (23/12: "não saiu nada hoje?"; 26/12: só 1 post): na rodada da tarde, vai um evento em destaque
        if (not itens_forcados and not pronto and not urgente and datetime.now(BRT).hour >= 16
                and _posts_hoje(hist) <= 1 and os.environ.get("GUIZO_SEM_DESTAQUE") != "1"):
            print("Dia fraco no feed: tento um evento em destaque.")
            os.environ["GUIZO_SEM_DESTAQUE"] = "1"  # o destaque cai no post normal se não achar evento: evita volta infinita
            cmd_destaque()
        return
    if not pronto or data.get("auto"):
        from news import article_text, materias_sobre
        from writer import editor_chefe
        fontes = [u.get("texto") or article_text(u["link"]) for u in (data.get("used") or [])[:3] if u.get("link")] + _radar_sobre(data)
        ed = editor_chefe(data, fontes)
        if ed and ed.get("falta") and not urgente:  # ficou pergunta sem resposta: procura em outras matérias antes de decidir
            outras = materias_sobre(plain_t(data["titulo"]))
            if not outras:
                from writer import pesquisar
                outras = [x for x in [pesquisar(data["titulo"], ed["falta"])] if x]
            if outras:
                ed = editor_chefe(data, fontes + outras) or ed
        if ed.get("publica") is False and not urgente:
            print("Editor-chefe barrou:", ed.get("falta"))
            if data.get("used"):
                mark_seen([i["key"] for i in data["used"] if i.get("key")])
            return _outra_pauta("falta o essencial: " + ", ".join(map(str, ed.get("falta") or []))[:150], itens_forcados, urgente)
        novo = str(ed.get("titulo") or "").strip()
        if 8 <= len(plain_t(novo)) <= 60 and not titulo_ruim(novo) and plain_t(novo) != plain_t(data["titulo"]):
            print("Editor-chefe corrigiu o título:", data["titulo"], "->", novo)
            data["titulo"] = novo
            if ed.get("subtitulo"):
                data["subtitulo"] = str(ed["subtitulo"])[:130]
        if len(str(ed.get("legenda") or "")) > 60:
            data["legenda"] = str(ed["legenda"]).replace("\\n", "\n")
        if ed.get("slide2_texto") and data.get("slide2_texto"):
            if ed["slide2_texto"] != data["slide2_texto"]:
                data.pop("cartoes", None)  # o editor mexeu no texto: cartão antigo pode ter o dado que ele corrigiu
            data["slide2_texto"] = ed["slide2_texto"]
            if isinstance(ed.get("cartoes"), list) and len(ed["cartoes"]) >= 2:
                data["cartoes"] = ed["cartoes"]
        if isinstance(ed.get("dados"), list):  # os quadrinhos da arte também passam pelo editor (27/12: lote encerrado ainda aparecia neles)
            data["dados"] = [x for x in ed["dados"] if isinstance(x, dict) and x.get("rotulo") and x.get("valor")][:2]
        data["fonte_principal"] = re.sub(r"\s*[(\[]?\bradar guizo\b[)\]]?", "", str(data.get("fonte_principal", ""))).strip(" -|") if "@" in str(data.get("fonte_principal", "")) else data.get("fonte_principal", "")
        if ed.get("quando") and data.get("tipo") in ("EVENTO", "NOVIDADE") and (not data.get("quando") or len(str(ed["quando"])) <= 70):  # tira dia que já passou
            data["quando"] = ed["quando"]
        if ed and data.get("tipo") == "ALERTA":  # o quadrinho da capa não pode dizer uma coisa e o título outra
            data["quando"] = str(ed.get("quando") or "")[:40]
            if re.match(r"(v[aá]rios|diversos|alguns|muitos)\b", str(data.get("onde", "")), re.I):
                data["onde"] = ""
        _completa_evento(data, {})  # tira "mais detalhes em breve" se ainda sobrou
    # ONDE/QUANDO só faz sentido em evento, novidade ou promo de lugar; em alerta/polícia/cidade some da arte
    # (e "Cascavel" como local nunca aparece: a página inteira é de Cascavel)
    if re.sub(r"[^a-z]", "", str(data.get("onde", "")).lower()) in ("", "cascavel", "cascavelpr", "emcascavel", "centrodecascavel"):
        data["onde"] = ""
    if data.get("tipo") not in ("EVENTO", "NOVIDADE", "ALERTA"):
        data["onde"], data["quando"] = "", ""
    elif data.get("tipo") == "ALERTA" and not data["onde"]:  # alerta só mostra o quadro se for de um lugar (bairro, rua, obra)
        data["quando"] = ""
    img, credit = _escolhe_foto(data, hist)
    if img and (faixa := art.palavra_faixa(data["titulo"])):  # aviso urgente: faixa atravessada, a capa que mais converte
        data["faixa"], data["foto_layout"], data["variante"] = faixa, "cheia", "cheia"
    # grade variada: capa sem foto alterna entre visuais e não repete o dos últimos posts
    if not img and data["tipo"] != "ALERTA" and not data.get("capa"):
        recentes = [h.get("capa") for h in hist[-3:]]
        ordem = ["cidade", "preta", "amarela", "papel"]
        ordem = ordem[len(hist) % 4:] + ordem[:len(hist) % 4]
        if re.search(r"R\$ ?\d|\d+\s?%|\d{2,}", data["titulo"]):  # tem número forte: ele vira a capa
            data["capa"] = "numero"
        else:
            data["capa"] = next((c for c in ordem if c not in recentes and not (c == "cidade" and "cidade" in [h.get("capa") for h in hist[-3:]])), "preta")
    elif img:
        data["capa"] = "foto"
        # grade variada: capa com foto alterna 3 layouts (texto embaixo / texto em cima / faixa amarela) sem repetir o anterior
        if data.get("foto_layout") == "cheia" and not data.get("chamada") and not data.get("variante"):
            ult = [h.get("variante") or "cheia" for h in hist[-2:] if h.get("capa") == "foto"]
            ordem = ["topo", "faixa", "cheia"]
            # imagem IA nasce com o assunto no alto e a base escura pro título: em "topo"/"faixa" sobrava um vazio preto embaixo
            data["variante"] = "cheia" if data.get("ia") else next((v for v in ordem if v not in ult), "topo")
    elif data["tipo"] == "ALERTA":
        data["capa"] = "alerta"
    kind = "text" if data.get("confronto") else ("photo" if img else ("alert" if data["tipo"] == "ALERTA" else "text"))
    completo = bool(data.get("urgente") or data.get("tema_tempo") or data.get("servico"))
    carrossel = bool(data.get("slide2_texto"))  # sempre com o slide final "Segue o guizo"
    cover = {"photo": lambda: art.cover_photo(data, img, credit, swipe=carrossel),
             "alert": lambda: art.cover_alert(data, swipe=carrossel),
             "text": lambda: art.cover_text(data, swipe=carrossel)}[kind]()
    extras = list(data.get("fotos_extra") or [])
    f2 = extras[0] if extras else ((img, credit) if img else (None, ""))
    f3 = extras[1] if len(extras) > 1 else f2
    pages = [cover]
    data["slide2_zoom"] = bool(img and not extras)  # mesma foto da capa: outro recorte no slide 2
    if carrossel:
        pages.append(art.detail_foto(data, f2[0], f2[1]))
        if data.get("servico"):
            pages.append(art.servico(data, f3[0], f3[1]))
        pages.append(art.cta())
    stamp = _stamp()
    out = ROOT / "media" / stamp[:6] / stamp
    if art.usa_tema(_perfil_da_colab(data, hist, cfg)):  # post com colab: fundo na cor do parceiro, resto continua guizo
        print("Tema do parceiro:", art.TEMA)
    slides = art.shoot(pages, out, "post")
    # PORTÃO DE QUALIDADE. Ordem das tentativas (regra do dono: foto em TUDO, capa só de texto é o último recurso):
    #   1) a arte como saiu;  2) nota baixa ou sem foto -> imagem IA no padrão herói (só rolê/evento/novidade/conversa);
    #   3) notícia de verdade sem foto -> foto de banco "ilustrativa";  4) só então capa de texto.
    from writer import revisar_arte
    nota_min = load_cfg().get("nota_minima_arte", 7)
    # aviso com faixa atravessada: modelo já aprovado. Aqui a revisão só barra foto errada ou sem nitidez (30/12: deu nota 5 pra
    # faixa, por "fugir das referências", e o "Sem água no Presidente" saiu com a capa preta velha)
    ruim = lambda r: r.get("foto_combina") is False or r.get("foto_nitida") is False or (not data.get("faixa") and (r.get("nota") or 10) < nota_min)
    auto = not pronto or bool(data.get("auto"))  # post escrito à mão pelo Rafael (pronto.json) sai como ele mandou
    especial = bool(data.get("confronto"))  # placar tem capa própria; alerta sem foto tenta foto de banco (capa preta lisa foi reprovada em 06/12)

    def _capa_com_foto(u, c, ia):
        """Refaz a capa com a foto nova (tela cheia). A foto antiga foi reprovada na revisão: não vai
        para o slide 2 (26/12: rosto cortado de um vídeo do bar apareceu lá)."""
        nonlocal img, credit, kind, slides
        img, credit = u, c
        data["ia"], data["capa"], data["foto_layout"], data["foco"] = ia, "foto", "cheia", "50% 45%"
        if ia:  # a foto de IA tem a base escura pro título: "topo" cobria os copos
            data["variante"] = "cheia"
        if not data.get("chamada") and not data.get("variante"):
            ult = [h.get("variante") or "cheia" for h in hist[-2:] if h.get("capa") == "foto"]
            data["variante"] = "cheia" if ia else next((v for v in ["topo", "faixa", "cheia"] if v not in ult), "topo")
        kind = "photo"
        pages[0] = art.cover_photo(data, img, credit, swipe=carrossel)
        if carrossel:
            if not data.get("fotos_extra"):
                pages[1] = art.detail_foto(data, img, credit)
            if data.get("servico") and len(pages) > 3 and not data.get("fotos_extra"):
                pages[2] = art.servico(data, img, credit)
        slides = art.shoot(pages, out, "post")

    rev = revisar_arte(slides[0], plain_t(data["titulo"]), bool(img))
    if data.get("faixa") and not ruim(rev):
        rev["nota"] = max(rev.get("nota") or 0, nota_min)
    tentativas = [f"1ª: nota {rev.get('nota')} ({kind})"]
    if ruim(rev) and auto and not especial and not data.get("ia") and _ia_ok(data) and _cena(data):
        from foto_ia import ilustrativa
        u, c = ilustrativa(data["busca_foto"])
        if u:
            print("Arte abaixo do padrão (nota", rev.get("nota"), "), refaço com foto IA herói:", rev.get("problemas"))
            _capa_com_foto(u, c, True)
            rev = revisar_arte(slides[0], plain_t(data["titulo"]), True)
            tentativas.append(f"IA herói: nota {rev.get('nota')}")
    if ruim(rev) and auto and not especial and not data.get("ia") and not _ia_ok(data) and data.get("busca_foto"):
        # notícia de verdade: nunca IA. Tenta outra foto de banco do mesmo tipo de coisa antes de cair no texto.
        from news import stock_photos
        for u, c in stock_photos(data["busca_foto"], 4):
            if u == img or not _baixa_foto(u):
                continue
            print("Notícia com capa fraca (nota", rev.get("nota"), "): tento foto de banco ilustrativa.")
            guarda = (img, credit, kind, data.get("capa"), data.get("foto_layout"), data.get("foco"), list(pages), list(slides), dict(rev))
            _capa_com_foto(u, c, False)
            rev2 = revisar_arte(slides[0], plain_t(data["titulo"]), True)
            tentativas.append(f"banco: nota {rev2.get('nota')}")
            if (rev2.get("nota") or 0) > (rev.get("nota") or 0) and rev2.get("foto_combina") is not False:
                rev = rev2
            else:  # a foto de banco não melhorou: volta ao que era
                img, credit, kind, data["capa"], data["foto_layout"], data["foco"], pages[:], slides, rev = guarda
                slides = art.shoot(pages, out, "post")
            break
    # último recurso: foto REAL reprovada de verdade (não combina, pixelada ou nota < 6) vira capa de texto.
    # Imagem IA no padrão herói não cai pra texto: texto puro é sempre pior que ela (nota 3 no post de 05/12).
    if img and not data.get("ia") and auto and (rev.get("foto_combina") is False or rev.get("foto_nitida") is False or (rev.get("nota") or 10) < 6):
        print("Capa com foto reprovada, refaço só com texto:", rev.get("problemas"))
        img, credit = None, ""
        if data["tipo"] == "ALERTA" and not data.get("confronto"):
            kind, data["capa"] = "alert", "alerta"
            pages[0] = art.cover_alert(data, swipe=carrossel)
            slides = art.shoot(pages, out, "post")
            tentativas.append("alerta sem foto")
        elif not especial:
            data["capa"] = "numero" if re.search(r"R\$ ?\d|\d+\s?%|\d{2,}", data["titulo"]) else "cidade"
            kind = "text"
            pages[0] = art.cover_text(data, swipe=carrossel)
            slides = art.shoot(pages, out, "post")
            tentativas.append("texto")
    print("Portão de qualidade:", " -> ".join(tentativas))
    _registra_qualidade(data, rev, stamp, kind, tentativas)
    # nota muito baixa não sai (22/12: "comércio até h", nota 2, foi publicado e teve de ser apagado à mão)
    if not DRY and auto and (rev.get("nota") or 10) < load_cfg().get("nota_bloqueio", 5):
        _avisa(f"🛑 Não publiquei \"{plain_t(data['titulo'])}\": a revisão deu nota {rev.get('nota')}.\n"
               + "\n".join("- " + str(x) for x in (rev.get("problemas") or [])[:3]))
        if data.get("used"):
            mark_seen([i["key"] for i in data["used"] if i.get("key")])
        return _outra_pauta(f"nota {rev.get('nota')}", itens_forcados, urgente)
    if not DRY and (rev.get("nota") or 10) < nota_min:
        _avisa(f"⚠️ Saiu abaixo da nota {nota_min}: \"{plain_t(data['titulo'])}\" (nota {rev.get('nota')}, capa {kind}).\n"
               + "\n".join("- " + str(x) for x in (rev.get("problemas") or [])[:3]))
    if auto and len(slides) > 2:  # páginas do meio com defeito grave saem (capa e chamada final ficam)
        from writer import revisar_paginas
        ruins = revisar_paginas(slides[1:-1], f"{datetime.now(BRT):%d/%m/%Y}")
        if ruins:
            slides = [x for i, x in enumerate(slides) if i - 1 not in ruins or i in (0, len(slides) - 1)]
    if data.get("confronto"):
        story_html = art.cover_versus(data, h=1920)
    else:  # o cartão do story mostra a foto ou, sem foto, a própria capa do feed
        story_html = art.story_from(kind, data, img or slides[0].resolve().as_uri(), credit if img else "")
    story = art.shoot([story_html], out, "story", h=1920)[0]
    if "radar guizo" in str(data.get("fonte_principal", "")).lower():  # nome interno: quem lê precisa ver o perfil da casa
        m = re.search(r"@?([a-z0-9._]{4,30})\)?\s*$", str(data["fonte_principal"]).lower())
        data["fonte_principal"] = f"@{m.group(1)}" if m and m.group(1) not in ("guizo", "dos", "estabelecimentos") else ""
    fonte = f"\n\n📰 Fonte: {data['fonte_principal']}" if data.get("fonte_principal") else ""
    # estabelecimento/organizador: marca o @ na legenda e na foto (divulgação de verdade)
    marcar = [m.strip().lstrip("@").lower() for m in (data.get("marcar") or [data.get("perfil_instagram", "")])]
    marcar = [m for m in marcar if re.fullmatch(r"[a-z0-9._]{2,30}", m) and m != "guizocascavel"]
    if marcar:
        fonte = f"\n\n📌 {' '.join('@' + m for m in marcar)}" + fonte
    ctas = [c for c in CTAS if c.split()[0].lower() not in data["legenda"].lower()] or CTAS[:1]  # não pede "marca" ou "salva" duas vezes
    caption = (f"{data['legenda']}\n\n{ctas[len(hist) % len(ctas)]}{fonte}"
               f"\n\n{_tags(cfg, data.get('hashtags', []))}")[:2200]
    print("LEGENDA:\n" + caption)
    if DRY:
        _preview(slides + [story], caption)
        return
    visto_antes = SEEN.read_text() if SEEN.exists() else None
    mark_seen([i["key"] for i in items])
    if img and (b := _baixa_foto(img)):
        revisor.guarda_capa(b[0], plain_t(data["titulo"]))
    hist.append({"titulo": data["titulo"], "tipo": data["tipo"], "quando": stamp, "engajamento": bool(data.get("engajamento")), "capa": data.get("capa"), "variante": data.get("variante"), "links": [u.get("link") for u in data["used"]], "colab": bool(marcar or data.get("colab")), **({"agente": data["agente"]} if data.get("agente") else {}), **({"comercial": True} if fiscal.comercial(data) else {}),
                 "pauta": next((u.get("pauta") for u in data["used"] if u.get("pauta")), None),
                 "reel": {"titulo": data["titulo"], "tipo": data["tipo"], "selo": data.get("selo", ""), "onde": data.get("onde", ""),
                          "quando": data.get("quando", ""), "img": img, "credit": credit, "texto": data.get("slide2_texto", ""),
                          "roteiro": data.get("reel_roteiro", ""), "narrar": bool(data.get("reel_narrar", True)),
                          "legenda": caption, "feito": bool(data.get("engajamento"))}})
    _save(HISTORY, hist[-300:])
    _push(f"post {stamp}")
    from instagram import IG
    ig = IG()
    # convite de colaboração para o perfil citado: se aceitar, o post aparece pros seguidores dele; se não, segue normal
    convida = [m for m in marcar if m not in (cfg.get("sem_convite") or [])]
    colab = data.get("colab") or (convida[:1] if convida else None) or ([parc] if (parc := _parceiro(data, hist[:-1], cfg)) else None)
    if colab:
        print("Convite de colab:", colab)
        hist[-1]["convites"] = [c.lstrip("@") for c in colab]
    ia = bool(data.get("ia"))  # rótulo "Feito com IA" quando a foto é ilustrativa gerada
    mid = _publicar(lambda: (ig.post_carousel([_url(x) for x in slides], caption, marcar=marcar, colab=colab, ai_generated=ia) if len(slides) > 1
                             else ig.post_image(_url(slides[0]), caption, marcar=marcar, colab=colab, ai_generated=ia)),
                    HISTORY, stamp, lambda: visto_antes is not None and SEEN.write_text(visto_antes))
    print("Publicado:", mid)
    hist[-1]["mid"], hist[-1]["nota"] = mid, rev.get("nota")
    _save(HISTORY, hist[-300:])
    page = cfg.get("facebook_page_id")
    if page:
        try:
            import facebook
            fb_txt = (data.get("legenda_facebook") or data["legenda"]) + (f"\n\nFonte: {data['fonte_principal']}" if data.get("fonte_principal") else "") + "\n\nSiga o Guizo Cascavel para saber tudo da cidade."
            print("Facebook:", facebook.publicar(str(page), [_url(x) for x in slides], fb_txt))
        except Exception as e:
            print("Facebook pulado:", e)
    # story sai junto com cada post (antes ficava numa fila e saía horas depois, já velho)
    try:
        time.sleep(20)
        print("Story:", ig.post_story(_url(story)) if _story_do_feed() else "não (story só exclusivo; o Rafael reposta o feed na mão)")
    except Exception as e:
        print("Story falhou:", e)
    _git(["state"], f"post publicado {stamp}")


# ------------------------------------------------------------------ agenda
def _periodo():
    now = datetime.now(BRT)
    sexta = now + timedelta(days=(4 - now.weekday()) % 7)
    domingo = sexta + timedelta(days=2)
    return f"fim de semana de {sexta.day:02d}/{sexta.month:02d} a {domingo.day:02d}/{domingo.month:02d}", \
        f"{sexta.day} a {domingo.day}/{domingo.month:02d}" if sexta.month == domingo.month else f"{sexta.day}/{sexta.month:02d} a {domingo.day}/{domingo.month:02d}"


def _intervalo(d0, d1):
    """('04 A 06', 'DEZ') para a capa da agenda."""
    m = ["", "JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]
    if d0.month == d1.month:
        return f"{d0.day:02d} A {d1.day:02d}", m[d1.month]
    return f"{d0.day:02d}/{d0.month:02d} A {d1.day:02d}/{d1.month:02d}", ""


CARTAZES = ROOT / "state" / "cartazes.json"


def _cartaz_atrasado(e) -> bool:
    """Lê a data escrita no cartaz (uma vez por imagem, guardada em state/cartazes.json) e compara com o dia do evento."""
    import hashlib
    from reel import cartaz_atrasado
    if DRY and not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    if e.get("cheia") or "ilustrativa" in str(e.get("credito", "")).lower() or not e.get("data"):
        return False
    try:
        mem = _load(CARTAZES, {})
        k = "v2-" + hashlib.sha1(str(e["img"]).encode()).hexdigest()[:16]  # v2 (31/12): lê todas as datas do cartaz, não só a primeira
        if k not in mem:
            b = _baixa_foto(e["img"])
            if not b:
                return False
            from writer import ler_cartaz
            lido = ler_cartaz(b[0])
            if not lido:
                return False
            mem[k] = ", ".join(str(x) for x in (lido.get("datas") or [lido.get("data")]) if x)
            _save(CARTAZES, dict(list(mem.items())[-300:]))
        return cartaz_atrasado(mem[k], e["data"])
    except Exception as ex:
        print("Conferência do cartaz falhou:", str(ex)[:120])
        return False


def _fotos(evs, ia=0):
    """Foto de cada evento. Com `ia`, até esse tanto de imagens IA para evento sem foto ou com cartaz repetido (o cartaz
    "agenda da semana" da casa serve para 4 festas: só a 1ª fica com ele). Página sem foto nenhuma saía só com o guizo."""
    import hashlib
    from news import event_photo
    from writer import aplica_fichas
    aplica_fichas(evs)
    usadas = set()
    for e in evs:
        if e.get("img") and _cartaz_atrasado(e):
            print("Cartaz com data antiga, não uso:", e.get("nome"))
            e.pop("img", None)
            e["sem_cartaz"] = True
        if not e.get("img") and not e.get("sem_cartaz"):
            e["img"], e["credito"] = event_photo(e["nome"])
        if e.get("img") and e["img"] not in usadas:
            usadas.add(e["img"])
            continue
        if not ia:
            continue
        try:
            from foto_ia import ilustrativa
            from writer import cena_evento
            ch = hashlib.sha1(f"{e.get('nome', '')}|{e.get('onde', '')}".lower().encode()).hexdigest()[:12]
            f = ROOT / "media" / "ia" / f"ev-{ch}.jpg"  # agenda, stories de hoje e de amanhã usam a mesma: gera uma vez
            if not f.exists():
                u, _ = ilustrativa(cena_evento(e))
                if not u:
                    continue
                ia -= 1
                from urllib.parse import unquote, urlparse
                shutil.copy(unquote(urlparse(u).path), f)
            e["img"], e["credito"], e["cheia"] = f.resolve().as_uri(), "Imagem ilustrativa (IA)", True
        except Exception as ex:
            print("Imagem do evento falhou:", e.get("nome"), str(ex)[:120])


def cmd_agenda():
    """Quinta 17:20: post com a agenda do fim de semana (capa com fotos, a lista completa com horário e um slide por evento).
    O story repete a lista completa."""
    import art
    from events import read_sources
    from writer import write_agenda
    cfg = load_cfg()
    hist = _load(AGENDAS, [])
    periodo_ia, periodo_arte = _periodo()
    now = datetime.now(BRT)
    sexta = now + timedelta(days=(4 - now.weekday()) % 7)
    intervalo, mes = _intervalo(sexta, sexta + timedelta(days=2))
    a = write_agenda(read_sources(), periodo_ia, [h["titulo"] for h in hist])
    if not a:
        print("Poucos eventos confiáveis para montar a agenda.")
        return
    todos = list(a["eventos"])
    validos = revisor.eventos_validos(todos, max(now, sexta).date(), (sexta + timedelta(days=2)).date())
    evs = validos[:10]
    if len(evs) < 3:
        print("Depois da revisão sobraram poucos eventos para a agenda.")
        return
    titulo = "O que fazer no fim de semana"
    evs = revisor.equilibra(validos, 7)  # carrossel: capa + lista + 7 eventos + fim = 10 páginas, o limite do Instagram
    _fotos(evs, ia=5)
    stamp = _stamp()
    out = ROOT / "media" / stamp[:6] / f"{stamp}-agenda"

    def monta(evs):
        gancho = f"*{len(evs)} rolês* pro teu fim de semana"  # manchete da capa: a pessoa entende em 1 segundo o que ganha arrastando
        pages = ([art.agenda_capa("Agenda do fim de semana", intervalo, mes, evs, gancho=gancho), art.agenda_grade(titulo, periodo_arte, evs)] +
                 [art.agenda_evento(e, i + 3, len(evs) + 3) for i, e in enumerate(evs)] + [art.agenda_fim()])
        return art.shoot(pages, out, "agenda")
    antes = evs
    slides, evs = _sem_paginas_ruins(monta(evs), evs, 2, monta, 3)
    # na legenda pode ficar evento que não coube nas páginas; sai só o que a revisão reprovou
    a["legenda"] = revisor.limpa_legenda(a["legenda"], todos, [e for e in validos if e in evs or e not in antes])
    story = art.shoot([art.agenda_grade(titulo, periodo_arte, evs, h=1920)], out, "story", h=1920)[0]
    caption = f"{a['legenda']}\n\n{_tags(cfg, a.get('hashtags', []) + ['agendacascavel', 'oquefazeremcascavel'])}"[:2200]
    print("LEGENDA:\n" + caption)
    if DRY:
        _preview(slides + [story], caption)
        return
    hist.append({"titulo": periodo_ia, "quando": stamp, "eventos": [e["nome"] for e in evs], "modo": "fds"})
    _save(AGENDAS, hist[-100:])
    _push(f"agenda {stamp}")
    from instagram import IG
    ig = IG()
    print("Agenda publicada:", _publicar(lambda: ig.post_carousel([_url(x) for x in slides], caption, ai_generated=any(e.get("cheia") for e in evs)), AGENDAS, stamp))
    time.sleep(20)
    print("Story da agenda:", ig.post_story(_url(story)) if _story_do_feed() else "não (story só exclusivo; o Rafael reposta o feed na mão)")


LISTAS = ROOT / "config" / "listas.yaml"


def _listas():
    import yaml
    return (yaml.safe_load(LISTAS.read_text(encoding="utf-8")) or []) if LISTAS.exists() else []


def _lista_pendente():
    feitas = {h.get("lista") for h in _load(AGENDAS, [])}
    return next((l for l in _listas() if l.get("id") not in feitas and len(l.get("lugares", [])) >= 3), None)


def cmd_lista():
    """Quarta 17:20: lista que a galera salva e manda pros amigos ('5 pastéis pra conhecer em Cascavel').
    Só lugares reais, levantados pelo radar em config/listas.yaml (com foto e @ de cada lugar)."""
    import art
    cfg = load_cfg()
    l = _lista_pendente()
    if not l:
        print("Nenhuma lista pronta.")
        return
    lugares = [dict(x) for x in l["lugares"][:8]]
    # foto grande e bonita de cada lugar (IA, ilustrativa) + a logo real do lugar: nada de print ou cartaz pequeno
    from foto_ia import gerar, heroi
    varia = ["with melted cheese stretching as it is pulled apart", "cut open showing seasoned ground beef filling",
             "cut open showing shredded chicken with corn and creamy cheese", "two pastels on a rustic wooden board with napkin",
             "close-up of the bubbly crispy golden crust", "with a small bowl of hot sauce beside it"]
    ia = False
    for i, x in enumerate(lugares):
        f = gerar(heroi(x.get("prato") or f"A golden crispy Brazilian pastel (deep-fried rectangular pastry) {varia[i % len(varia)]}, "
                        "served on a plate in a cozy Brazilian snack bar"))
        if f:
            x["foto"], ia = f.resolve().as_uri(), True
        elif x.get("img"):
            x["foto"] = x["img"]
        lg = ROOT / "media" / "fotos" / f"logo-{str(x.get('perfil', '')).lstrip('@').replace('.', '_')}.jpg"
        if lg.exists():
            x["logo"] = lg.resolve().as_uri()
    cred = "Imagem ilustrativa (IA)" if ia else "Imagem ilustrativa"
    pages = [art.lista_capa2(l["titulo"], l.get("subtitulo", ""), lugares, credito=cred)] + \
            [art.lista_item2(x, i + 1, len(lugares), credito=cred) for i, x in enumerate(lugares)] + [art.lista_fim()]
    stamp = _stamp()
    out = ROOT / "media" / stamp[:6] / f"{stamp}-lista"
    slides = art.shoot(pages, out, "lista")
    story = art.shoot([art.lista_capa2(l["titulo"], l.get("subtitulo", ""), lugares, h=1920, credito=cred)], out, "story", h=1920)[0]
    linhas = "\n".join(f"{i + 1}. {x['nome']}" + (f" — {x['bairro']}" if x.get("bairro") else "") +
                       (f" @{x['perfil'].lstrip('@')}" if x.get("perfil") else "") for i, x in enumerate(lugares))
    caption = (f"{l.get('gancho') or l['titulo']} 👇\n\n{linhas}\n\n"
               f"Faltou algum? Comenta aqui que a gente confere 👀\n📌 Salva pra não esquecer e manda pra quem vai com você\n\n"
               f"{_tags(cfg, l.get('hashtags', []) + ['cascavel', 'ondecomeremcascavel'])}")[:2200]
    print("LEGENDA:\n" + caption)
    if DRY:
        _preview(slides + [story], caption)
        return
    hist = _load(AGENDAS, [])
    hist.append({"titulo": l["titulo"], "quando": stamp, "lista": l.get("id"), "modo": "lista"})
    _save(AGENDAS, hist[-100:])
    _push(f"lista {stamp}")
    from instagram import IG
    ig = IG()
    marcar = [x["perfil"].lstrip("@") for x in lugares if x.get("perfil")][:5]
    _git(["media"], f"lista fotos {stamp}")
    print("Lista publicada:", ig.post_carousel([_url(x) for x in slides], caption, marcar=marcar or None, ai_generated=ia))
    time.sleep(20)
    print("Story da lista:", ig.post_story(_url(story)) if _story_do_feed() else "não (story só exclusivo; o Rafael reposta o feed na mão)")


def _brl(v):
    return f"R$ {v:.2f}".replace(".", ",")


def _combustivel_pendente():
    """Sai 1x por semana (terça à tarde), depois que a ANP solta a planilha da semana."""
    semana = datetime.now(BRT).strftime("%G-%V")
    return not any(h.get("modo") == "combustivel" and h.get("semana") == semana for h in _load(AGENDAS, []))


def _anp_velha(semana, hoje=None, dias=12) -> int:
    """Dias desde o fim da semana pesquisada ("20/12 a 26/12"), se passar de `dias`; 0 = pesquisa fresca."""
    hoje = hoje or datetime.now(BRT).date()
    m = re.findall(r"(\d{2})/(\d{2})", str(semana))
    if len(m) < 2:
        return 999
    fim = hoje.replace(year=hoje.year, month=int(m[-1][1]), day=int(m[-1][0]))
    if (fim - hoje).days > 180:  # pesquisa de dezembro lida em janeiro
        fim = fim.replace(year=fim.year - 1)
    n = (hoje - fim).days
    return n if n > dias else 0


def _foto_ia_fixa(nome, cena):
    """Imagem IA que serve toda semana (gera uma vez, fica em media/ia/fixa-<nome>.jpg). Devolve (uri, crédito) ou (None, "")."""
    f = ROOT / "media" / "ia" / f"fixa-{nome}.jpg"
    try:
        if not f.exists():
            from urllib.parse import unquote, urlparse
            from foto_ia import ilustrativa
            u, _ = ilustrativa(cena)
            if not u:
                return None, ""
            shutil.copy(unquote(urlparse(u).path), f)
        return f.resolve().as_uri(), "Imagem ilustrativa (IA)"
    except Exception as ex:
        print("Imagem fixa falhou:", str(ex)[:120])
        return None, ""


def cmd_combustivel():
    """Post de utilidade da semana: os 5 postos com a gasolina mais barata de Cascavel (pesquisa oficial da ANP)
    e se o etanol compensa. Conteúdo que a galera salva e manda no grupo."""
    import art
    from combustivel import resumo
    cfg = load_cfg()
    try:
        r = resumo()
    except Exception as e:
        print("Combustível: sem dados da ANP agora:", str(e)[:300])
        return False
    if not DRY and (velha := _anp_velha(r["semana"])):
        print("Combustível: a última pesquisa da ANP é antiga, não publico:", r["semana"], velha)
        return False
    g, e = r["gasolina"], r["etanol"]
    menor, maior = g[0]["preco"], g[-1]["preco"]
    linhas = [{"nome": x["posto"], "info": " · ".join(y for y in (x["endereco"], x["bairro"]) if y), "valor": _brl(x["preco"])} for x in g[:5]]
    d = {"titulo": f"Gasolina a *{_brl(menor)}* em Cascavel: onde tá mais barata", "tipo": "CIDADE", "capa": "photo", "selo": "TEU BOLSO", "foto_layout": "cheia",
         "subtitulo": f"A diferença entre postos chega a {_brl(maior - menor)} por litro"}
    rod = f"Fonte: ANP, levantamento semanal de preços ({r['semana']}). Preços pesquisados nos postos; podem mudar."
    # capa com foto: a só de texto rende menos da metade (37 contra 79 de alcance em dezembro)
    foto, cred = _foto_ia_fixa("gasolina", "Close-up of a hand holding a fuel pump nozzle filling a car at a gas station at dusk, warm canopy lights reflecting on the car paint, shallow depth of field")
    pages = [art.cover_photo(d, foto, cred, swipe=True) if foto else art.cover_text(dict(d, capa="numero"), swipe=True),
             art.ranking('Gasolina mais <span style="color:#FFD21F">barata</span>', f"Os {len(linhas)} menores preços da semana · {r['postos']} postos pesquisados pela ANP", linhas, rod, swipe=True)]
    if e:
        le = [{"nome": x["posto"], "info": " · ".join(y for y in (x["endereco"], x["bairro"]) if y), "valor": _brl(x["preco"])} for x in e[:5]]
        conta = f"Etanol a {round(100 * r['media_eta'] / r['media_gas'])}% da gasolina: {'compensa abastecer com etanol' if r['compensa_etanol'] else 'ainda vale mais a gasolina'}."
        pages.append(art.ranking('E o <span style="color:#FFD21F">etanol</span>?', conta, le, rod, swipe=True))
    pages.append(art.cta_segue("A gente avisa onde a gasolina tá mais barata"))
    stamp = _stamp()
    out = ROOT / "media" / stamp[:6] / f"{stamp}-combustivel"
    slides = art.shoot(pages, out, "post")
    story = art.shoot([art.ranking('Gasolina mais <span style="color:#FFD21F">barata</span> da semana', f"Cascavel · {r['semana']}", linhas, rod, h=1920)], out, "story", h=1920)[0]
    top = "\n".join(f"{i + 1}. {x['posto']} ({x['bairro'] or x['endereco']}): {_brl(x['preco'])}" for i, x in enumerate(g[:5]))
    dif = maior - menor
    caption = (f"A mesma gasolina, {_brl(dif)} de diferença por litro ⛽ Num tanque de 50 litros, são {_brl(dif * 50)}.\n\n"
               f"Os mais baratos de Cascavel, entre os {r['postos']} postos que a ANP pesquisou de {r['semana']}:\n\n{top}\n\n"
               + (f"E o etanol? Na média de {_brl(r['media_eta'])}, {'compensa' if r['compensa_etanol'] else 'não compensa'} (regra dos 70%).\n\n" if e else "")
               + "O preço muda rápido: confere na bomba antes de encher.\n\nAchou mais barato? Conta o posto aqui 👇\n\n📰 Fonte: ANP\n\n"
               f"{_tags(cfg, ['gasolinacascavel', 'combustivel'])}")[:2200]
    print("LEGENDA:\n" + caption)
    if DRY:
        _preview(slides + [story], caption)
        return True
    hist = _load(AGENDAS, [])
    hist.append({"titulo": d["titulo"], "quando": stamp, "modo": "combustivel", "semana": datetime.now(BRT).strftime("%G-%V")})
    _save(AGENDAS, hist[-100:])
    _push(f"combustível {stamp}")
    from instagram import IG
    ig = IG()
    print("Combustível publicado:", ig.post_carousel([_url(x) for x in slides], caption, ai_generated=bool(foto)))
    time.sleep(20)
    print("Story do combustível:", ig.post_story(_url(story)) if _story_do_feed() else "não (story só exclusivo; o Rafael reposta o feed na mão)")
    return True


def _alerta_pendente(a, hist=None, agora=None):
    """Um post de alerta a cada 3 dias (no verão tem alerta toda semana); se subir de laranja para vermelho, sai de novo."""
    agora = agora or datetime.now(BRT)
    for h in hist if hist is not None else _load(AGENDAS, []):
        q = _quando(h.get("quando"))
        if h.get("modo") == "alerta" and q and agora - q < timedelta(days=3) and int(h.get("nivel") or 7) >= a["nivel"]:
            return False
    return True


def _textos_alerta(a, agora=None):
    """Título, slides e legenda do alerta, só com o que o Inmet escreveu no aviso."""
    agora = agora or datetime.now(BRT)
    chuva = re.search(r"tempestade|vendaval|chuva", a["tipo"], re.I)
    if a["vento"] and int(a["vento"][1]) >= 60:
        titulo = f"Alerta de temporal hoje: vento de até *{a['vento'][1]} km/h*"
    elif a["mm"]:
        titulo = f"Alerta de chuva forte hoje: até *{a['mm'][1]} mm*"
    else:
        titulo = f"Cascavel em *alerta {a['cor']}* hoje: {a['tipo'].lower()}"
    de = lambda x, u: f"de {x[0]} a {x[1]} {u}" if x[0] else f"de até {x[1]} {u}"
    nums = ([{"rotulo": "VENTO ATÉ", "valor": f"{a['vento'][1]} km/h"}] if a["vento"] else []) + \
           ([{"rotulo": "CHUVA ATÉ", "valor": f"{a['mm'][1]} mm"}] if a["mm"] else []) + \
           ([{"rotulo": "GRANIZO", "valor": "Pode ter"}] if a["granizo"] else [])
    nivel = "o nível mais alto, de grande perigo" if a["nivel"] >= 8 else "o nível do meio, de perigo"
    dia = f"{DIAS_PT[agora.weekday()]}, {agora.day:02d}/{agora.month:02d}"
    texto = (f"O Inmet pôs Cascavel em alerta {a['cor']}. Vale {a['quando']}, hoje, {dia}.\n\n"
             f"{a['cor'].capitalize()} é {nivel}. É previsão: pode pegar um bairro e não pegar outro."
             + ("\n\nO aviso cita risco de falta de luz, queda de árvore e alagamento." if chuva and re.search("energia", a["risco"]) and re.search("rvore", a["risco"]) and "alagamento" in a["risco"] else ""))
    if not nums:
        texto += "\n\n" + a["risco"][:260]
    fazer = (["Recolhe o que tá solto no quintal e na sacada", "Não para o carro nem se abriga embaixo de árvore", "Tira os aparelhos da tomada",
              "Emergência: 199 Defesa Civil ou 193 Bombeiros"] if chuva else ["Acompanha a Defesa Civil: 199", "Emergência: 193 Bombeiros ou 192 Samu"])
    leg = (f"{'Temporal' if chuva else a['tipo'].capitalize()} hoje em Cascavel? O Inmet colocou a cidade em alerta {a['cor']} {'⛈' if chuva else '⚠️'}\n\n"
           f"⏰ {a['quando'][0].upper() + a['quando'][1:]}, hoje, {dia}\n"
           + (f"💨 Vento {de(a['vento'], 'km/h')}\n" if a["vento"] else "") + (f"🌧 Chuva {de(a['mm'], 'mm no dia')}\n" if a["mm"] else "")
           + ("🧊 Pode cair granizo\n" if a["granizo"] else "") + ("" if nums else a["risco"][:300] + "\n")
           + f"\n{a['cor'].capitalize()} é {nivel}. É previsão: pode pegar um bairro e não pegar outro, mas dá tempo de se preparar.\n\n"
           + "\n".join("✅ " + x for x in fazer[:-1]) + "\n📞 199 Defesa Civil · 193 Bombeiros" + (" · Faltou luz: Copel 0800 51 00 116" if chuva else "")
           + "\n\nJá começou aí? Conta o bairro. E manda no grupo da família.\n\n" + f"📰 Fonte: Inmet, aviso {a['id']}")
    d = {"titulo": titulo, "tipo": "ALERTA", "selo": f"ALERTA {a['cor'].upper()}", "foto_layout": "cheia", "foco": "50% 40%",
         "subtitulo": f"Vale {a['quando']}. Aviso do Inmet pra Cascavel", "quando": f"{a['quando'][0].upper() + a['quando'][1:]}", "slide2_texto": texto, "numeros": nums, "fonte_principal": f"Inmet, aviso {a['id']}",
         "slide2_titulo": 'O que pode <span style="color:#FFD21F">vir</span>', "servico": fazer, "servico_titulo": "Se prepara"}
    return d, leg


def _capa_alerta(d, a):
    """Capa do alerta oficial com a palavra gigante (31/12): "TEMPORAL" em cima, o número embaixo, a hora em amarelo."""
    if not re.search(r"tempestade|vendaval|chuva|granizo", a["tipo"], re.I):
        return d
    if a["vento"] and int(a["vento"][1]) >= 60:
        t = f"Pode ter vento de até {a['vento'][1]} km/h hoje"
    elif a["mm"]:
        t = f"Pode chover até {a['mm'][1]} mm hoje"
    else:
        t = "Cascavel tá em alerta hoje"
    return dict(d, faixa="TEMPORAL", titulo=t, subtitulo="Pode cair granizo" if a["granizo"] else "", onde="")


def cmd_alerta(forcar=False):
    """Alerta laranja ou vermelho do Inmet para Cascavel, válido hoje: post com horário, números e o que fazer."""
    import art
    from news import stock_photos
    from weather import alerta_inmet
    from writer import escolher_foto
    a = alerta_inmet()
    print("Alerta do Inmet para Cascavel hoje:", a or "nenhum laranja/vermelho")
    if not a or not (forcar or _alerta_pendente(a)):
        return False
    d, leg = _textos_alerta(a)
    vistos, boas = set(), []
    chuva = re.search(r"tempestade|vendaval|chuva", a["tipo"], re.I)
    for q in (("storm clouds over city", "lightning storm city night", "dark storm clouds") if chuva else ("hot sun sky", "dramatic sky city")):
        for u, c in stock_photos(q, 3):
            if u in vistos or len(boas) >= 7:
                continue
            vistos.add(u)
            b = _baixa_foto(u)
            if b and b[1] >= 900 and b[2] >= 700:
                boas.append({"url": u, "credit": c or "Imagem ilustrativa", "bytes": b[0], "w": b[1], "h": b[2]})
    esc = escolher_foto(boas, plain_t(d["titulo"]), "Foto ilustrativa de céu de temporal: nuvem carregada ou raio, de preferência sobre cidade ou campo. "
                        "Reprove mar, praia, montanha, imagem de satélite, abstrata, com texto ou de lugar estrangeiro reconhecível.") if boas else None
    f = (boas[esc["i"]]["url"], boas[esc["i"]]["credit"]) if esc else (None, "")
    if esc:
        d["foco"] = esc.get("foco", "50% 40%")
    pages = [art.cover_photo(_capa_alerta(d, a), f[0], f[1], swipe=True) if f[0] else art.cover_alert(d, swipe=True),
             art.detail_foto(d, f[0], f[1]), art.servico(d, f[0], f[1]), art.cta_segue("A gente avisa antes do próximo temporal")]
    stamp = _stamp()
    slides = art.shoot(pages, ROOT / "media" / stamp[:6] / f"{stamp}-alerta", "post")
    caption = (leg + "\n\n" + _tags(load_cfg(), ["previsaodotempo", "temporal"] if chuva else ["previsaodotempo"]))[:2200]
    print("LEGENDA:\n" + caption)
    if DRY:
        _preview(slides, caption)
        return True
    hist = _load(AGENDAS, [])
    hist.append({"titulo": plain_t(d["titulo"]), "quando": stamp, "modo": "alerta", "nivel": a["nivel"], "aviso": a["id"]})
    _save(AGENDAS, hist[-100:])
    _push(f"alerta {stamp}")
    from instagram import IG
    print("Alerta publicado:", _publicar(lambda: IG().post_carousel([_url(x) for x in slides], caption), AGENDAS, stamp))
    return True


def _chuva_pendente():
    """Post autoral da chuva: no máximo 1 a cada 6 dias (só tempo não é legal; o do temporal trouxe 35 seguidores)."""
    corte = datetime.now(BRT) - timedelta(days=6)
    return not any(h.get("modo") == "chuva" and (_quando(h.get("quando")) or corte) > corte for h in _load(AGENDAS, []))


# datas em que a cidade inteira quer saber a mesma coisa: o post do tempo vira resposta para isso (27/12)
DATAS_TEMPO = {"12-24": "na véspera de Natal", "12-25": "no Natal", "12-31": "na virada"}


def cmd_chuva(forcar=False):
    """Post autoral "a semana de chuva": quanto choveu nos últimos dias e a previsão dia a dia, com número.
    Só sai quando a semana é de chuva de verdade (4 de 5 dias com chuva, ou 50 mm previstos, ou 40 mm em 2 dias).
    Os milímetros vêm do modelo de previsão (Open-Meteo): o post diz que é estimativa e aponta Simepar/Defesa Civil."""
    import art
    from news import fotos_tempo
    from weather import semana
    cfg = load_cfg()
    s = semana()
    prox, pas = s["proximos"], s["passados"]
    chuvosos = [d for d in prox if d["prob"] >= 60 and d["mm"] >= 1]
    total, acum = sum(d["mm"] for d in prox), sum(d["mm"] for d in pas)
    print(f"Chuva: {len(chuvosos)} de {len(prox)} dias com chuva, {total:.0f} mm previstos, {acum:.0f} mm nos últimos {len(pas)} dias")
    esp = next((x for x in prox if x["data"][5:] in DATAS_TEMPO), None)
    if esp:
        esp["quando"] = DATAS_TEMPO[esp["data"][5:]]
    if not (forcar or esp or os.environ.get("FORCAR_CHUVA") == "1" or len(chuvosos) >= 4 or total >= 50 or acum >= 40):
        return False
    pior = max(prox, key=lambda d: d["mm"])
    n = len(chuvosos)
    longo = {"SEG": "segunda", "TER": "terça", "QUA": "quarta", "QUI": "quinta", "SEX": "sexta", "SÁB": "sábado", "DOM": "domingo"}
    for x in prox:
        x["longo"] = longo.get(x["dia"], x["dia"].lower())
    if n == len(prox):
        titulo = f"Chuva *todo dia* até {prox[-1]['longo']}"
    else:
        titulo = f"Chuva em *{n} dos próximos {len(prox)} dias*" if n >= 3 else f"Vem cerca de *{total:.0f} mm* de chuva"
    d = {"titulo": titulo, "tipo": "CIDADE", "selo": "A SEMANA DO TEMPO", "foto_layout": "cheia", "foco": "50% 45%",
         "subtitulo": f"Cerca de {total:.0f} mm somados até {prox[-1]['longo']}. O dia mais carregado é {pior['longo']}, {pior['ddmm']}."}
    abre = "Semana de guarda-chuva em Cascavel 🌧\n\n"
    nt, prob, hora = {}, 0, ""
    if esp:
        from weather import noite
        nt = noite(esp["data"]) if esp["data"].endswith("12-31") else {}
        prob, mm = nt.get("prob", esp["prob"]), nt.get("mm", esp["mm"])
        resp = "Tudo indica que sim" if prob >= 70 else "Pode ser que sim" if prob >= 40 else "A chance é pequena"
        hora = "das 20h às 2h" if nt else "no dia"
        titulo = f"Vai chover *{esp['quando']}*?"
        d.update(titulo=titulo, selo="PREVISÃO", subtitulo=f"{resp}: {prob}% de chance {hora}, {esp['longo']} ({esp['ddmm']})."
                 + (f" Faz uns {nt['temp']}° na hora da festa." if nt.get("temp") else ""))
        abre = (f"Vai chover {esp['quando']} em Cascavel? {resp} 🌧\n\nPra {esp['longo']}, {esp['ddmm']}, a previsão dá {prob}% de chance de chuva {hora}"
                + (f", com uns {mm:.0f} mm" if mm >= 1 else "") + ". " + ("Festa ao ar livre? Já pensa no plano B.\n\n" if prob >= 40 else "\n\n"))
        for x in prox:
            x["marcado"] = x is esp
    # foto: a IA olha as candidatas de banco e escolhe a melhor (a 1ª que vinha do banco já saiu coisa abstrata e feia).
    # Nenhuma boa? Imagem ilustrativa de chuva na cidade (IA, com rótulo): é previsão, não foto de um fato que aconteceu.
    from news import stock_photos
    from writer import escolher_foto
    cands, vistos = [], set()
    for q in ("rain umbrella city street", "rainy street night lights", "heavy rain street"):
        cands += stock_photos(q, 3)
    cands += fotos_tempo("chuva", 2)
    boas = []
    for u, c in cands:
        if u in vistos or len(boas) >= 7:
            continue
        vistos.add(u)
        b = _baixa_foto(u)
        if b and b[1] >= 900 and b[2] >= 700:
            boas.append({"url": u, "credit": c or "Imagem ilustrativa", "bytes": b[0], "w": b[1], "h": b[2]})
    esc = escolher_foto(boas, "Chuva a semana toda em Cascavel", "Foto ilustrativa de chuva numa cidade: rua molhada, guarda-chuva, "
                        "céu carregado. Reprove imagem abstrata, científica, de outro país reconhecível ou com texto.") if boas else None
    ia = False
    if esc:
        fotos, d["foco"] = [(boas[esc["i"]]["url"], boas[esc["i"]]["credit"])], esc.get("foco", "50% 45%")
    else:
        from foto_ia import ilustrativa
        u, c = ilustrativa("Rainy evening on a wide avenue of a mid-sized Brazilian city, wet asphalt reflecting car headlights and street lamps, "
                           "a few people with umbrellas seen from behind, heavy rain streaks, dark storm clouds")
        fotos, ia = ([(u, c)] if u else []), bool(u)
    rod = (f"Fonte: Open-Meteo (modelo de previsão), consulta em {datetime.now(BRT):%d/%m às %Hh}. Os volumes são estimativa e podem mudar. "
           "Alerta oficial: Simepar e Defesa Civil (199).")
    linhas = [{"marca": x["dia"], "nome": f"{x['ddmm']} · {x['desc']}", "info": f"{x['min']}° a {x['max']}° · " + (f"{x['prob']}% no dia, {prob}% {hora}" if x is esp and nt else f"{x['prob']}% de chance de chuva"),
               "valor": f"{x['mm']:.0f} mm" if x["mm"] >= 1 else "pouca", "destaque": x is (esp or pior)} for x in prox]
    capa = art.cover_photo(d, fotos[0][0], fotos[0][1], swipe=True) if fotos else art.cover_text(dict(d, capa="numero"), swipe=True)
    pages = [capa, art.ranking('A semana <span style="color:#FFD21F">dia a dia</span>',
                               "Previsão para Cascavel: chance de chuva e volume esperado", linhas, rod, swipe=True), art.cta()]
    stamp = _stamp()
    out = ROOT / "media" / stamp[:6] / f"{stamp}-chuva"
    slides = art.shoot(pages, out, "post")
    passado = (f"Nos últimos {len(pas)} dias a estimativa é de {acum:.0f} mm na cidade.\n" if acum >= 5 else "")
    geral = (f"A previsão indica chuva {'todos os dias até ' + prox[-1]['longo'] if n == len(prox) else f'em {n} dos próximos {len(prox)} dias'}, com cerca de {total:.0f} mm somados. "
             f"O dia mais carregado deve ser {pior['longo']} ({pior['ddmm']}), com uns {pior['mm']:.0f} mm.\n{passado}")
    if esp and n < 2:
        geral = "Até lá, a semana deve ser mais seca do que molhada.\n"
    caption = (abre + geral +
               f"\nO dia a dia tá no carrossel. Os números são do modelo de previsão (Open-Meteo), então podem mudar. "
               f"Alerta oficial é com o Simepar e a Defesa Civil (199).\n\n"
               + ("Vai virar o ano onde? Conta aqui.\n\nSalva" if esp and esp["quando"] == "na virada" else "Como tá aí no teu bairro? Conta aqui.\n\nSalva") +
               f" e manda no grupo da família.\n\n"
               f"{_tags(cfg, ['chuvaemcascavel', 'previsaodotempo'])}")[:2200]
    print("LEGENDA:\n" + caption)
    if DRY:
        _preview(slides, caption)
        return True
    hist = _load(AGENDAS, [])
    try:
        if fotos and (b := _baixa_foto(fotos[0][0])):
            revisor.guarda_capa(b[0], plain_t(titulo))
    except Exception as e:
        print("Capa da chuva não entrou no controle de repetição:", str(e)[:100])
    hist.append({"titulo": plain_t(titulo), "quando": stamp, "modo": "chuva"})
    _save(AGENDAS, hist[-100:])
    _push(f"chuva {stamp}")
    from instagram import IG
    print("Post da chuva publicado:", IG().post_carousel([_url(x) for x in slides], caption, ai_generated=ia))
    return True


# ------------------------------------------------------------------ reel / story / clima
def cmd_reel_agenda(semana=False):
    """Reel com vários eventos juntos: segunda = a semana; quinta = o fim de semana; outros dias = hoje e amanhã."""
    from events import read_sources
    from news import event_photo
    from reel import make_reel_agenda
    from writer import write_agenda
    cfg = load_cfg()
    hist = _load(AGENDAS, [])
    if semana == "hoje_amanha":  # demais dias: o que rola hoje à noite e amanhã
        d0 = datetime.now(BRT); d1 = d0 + timedelta(days=1)
        periodo_ia = (f"hoje à noite ({DIAS_PT[d0.weekday()]} {d0.day:02d}/{d0.month:02d}) e amanhã "
                      f"({DIAS_PT[d1.weekday()]} {d1.day:02d}/{d1.month:02d}); só eventos desses dias")
        periodo_arte = f"{d0.day:02d}/{d0.month:02d} e {d1.day:02d}/{d1.month:02d}"
        titulo = "Hoje e amanhã"
    elif semana:
        periodo_ia, periodo_arte = _semana()
        titulo = "A semana"
    else:
        periodo_ia, periodo_arte = _periodo()
        titulo = "Fim de semana"
    a = write_agenda(read_sources(), periodo_ia, [h["titulo"] for h in hist])
    if not a:
        print("Poucos eventos para o reel de agenda: vai o reel normal.")
        return False
    ag = datetime.now(BRT)
    if semana == "hoje_amanha":
        de, ate = ag, ag + timedelta(days=1)
    elif semana:
        de, ate = ag, ag + timedelta(days=6 - ag.weekday())
    else:
        sexta = ag + timedelta(days=(4 - ag.weekday()) % 7)
        de, ate = max(ag, sexta), sexta + timedelta(days=2)
    validos = revisor.eventos_validos(a["eventos"], de.date(), ate.date())
    a["legenda"] = revisor.limpa_legenda(a["legenda"], a["eventos"], validos)
    evs = revisor.equilibra(validos, 7)
    if len(evs) < 3:
        print("Depois da revisão sobraram poucos eventos para o reel de agenda: vai o reel normal.")
        return False
    _fotos(evs)
    stamp = _stamp()
    out = ROOT / "media" / "reels" / f"{stamp}-agenda.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    try:  # reel animado no Remotion; se falhar, vai o reel antigo (ffmpeg)
        from reel import make_reel_remotion
        make_reel_remotion(a.get("gancho_reel") or titulo, periodo_arte, evs, out, seed=len(hist) * 11 + 5,
                           capa_busca="night party crowd lights")
    except Exception as e:
        if "sem fotos suficientes" in str(e):  # reel sem foto fica feio: não posta, a agenda sai só no feed/story
            print("Sem reel hoje:", e)
            return False
        print("Remotion falhou, uso o reel antigo:", str(e)[:400])
        make_reel_agenda(a.get("gancho_reel") or titulo, periodo_arte, evs, out, seed=len(hist) * 11 + 5)
    a["legenda"] = revisor.acerta_horas(a["legenda"], evs)
    caption = f"{a['legenda']}\n\n{_tags(cfg, a.get('hashtags', []) + ['agendacascavel', 'oquefazeremcascavel'])}"[:2200]
    print("LEGENDA:\n" + caption)
    if DRY:
        capa = _capa_reel(a.get("gancho_reel") or titulo, stamp, periodo=periodo_arte, eventos=evs, vez=sum(1 for x in hist if x.get("reel")))
        arq = ROOT / str(capa).split("/main/", 1)[-1] if capa else None
        _preview([out] + ([arq] if arq and arq.exists() else []), caption)
        return True
    import art
    story = art.shoot([art.agenda_grade({"A semana": "A semana em Cascavel", "Hoje e amanhã": "Hoje e amanhã em Cascavel"}.get(titulo, "O que fazer no fim de semana"),
                                        periodo_arte, evs, h=1920)], ROOT / "media" / stamp[:6] / f"{stamp}-agenda-story", "story", h=1920)[0]
    hist.append({"titulo": a.get("titulo_capa", titulo), "quando": stamp, "reel": True, "modo": str(semana),
                 "eventos": [e["nome"] for e in evs]})
    _save(AGENDAS, hist[-100:])
    _push(f"reel agenda {stamp}")
    from instagram import IG
    ig = IG()
    capa = _capa_reel(a.get("gancho_reel") or titulo, stamp, periodo=periodo_arte, eventos=evs, vez=sum(1 for x in hist if x.get("reel")))
    if _reel_manual(out, caption, a.get("gancho_reel") or titulo, capa):
        out.unlink(missing_ok=True)
        time.sleep(5)
        print("Story do reel (lista com horário):", ig.post_story(_url(story)) if _story_do_feed() else "não (story só exclusivo; o Rafael reposta o feed na mão)")
        _push(f"reel agenda {stamp}")
        return True
    print("Reel da agenda publicado:", _publicar(lambda: ig.post_reel_file(out, caption, thumb_offset=2400, cover_url=capa, musica=_musica_ig(out, True, len(hist)), ai_generated=bool(__import__("reel").LAST_CAPA.get("ia"))), AGENDAS, stamp))
    out.unlink(missing_ok=True)
    time.sleep(20)
    print("Story do reel (lista com horário):", ig.post_story(_url(story)) if _story_do_feed() else "não (story só exclusivo; o Rafael reposta o feed na mão)")  # reel se repete 1x no story, nada mais
    _push(f"reel agenda {stamp}")
    return True


def _story_do_feed():
    """Story repetindo post/reel do feed? Desligado (config story_repete_feed: false): o Rafael reposta na mão;
    o robô só faz stories exclusivos (A semana, Hoje/Amanhã em Cascavel, clima)."""
    return bool(load_cfg().get("story_repete_feed", False))


def _reel_manual(out, caption, titulo, capa_url):
    """Reel na mão (config reel_manual): o Instagram não aceita a música da biblioteca pelo robô, então o vídeo vai
    SEM a nossa trilha pro Telegram do Rafael, que posta com a música do Instagram. Devolve True se mandou."""
    if not load_cfg().get("reel_manual", True):
        return False
    import radar
    if not radar.tem_chat():
        print("Reel manual: Telegram ainda sem chat (mande /start pro bot). Publico sozinho como antes.")
        return False
    mudo = out.with_name(out.stem + "-sem-musica.mp4")
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-an", "-c:v", "copy", "-movflags", "+faststart", str(mudo)])
    video = mudo if r.returncode == 0 and mudo.exists() else out
    capa = None
    if capa_url:
        capa = str(capa_url) if not str(capa_url).startswith("http") else str(ROOT / str(capa_url).split("/main/", 1)[-1])
    ok = radar.enviar_reel(video, capa, caption, titulo)
    print("Reel mandado no Telegram pra postar na mão:" if ok else "Telegram falhou; publico sozinho:", titulo)
    mudo.unlink(missing_ok=True)
    return ok


def cmd_musicas():
    """Gera as trilhas pedidas em config/musicas.yaml (Lyria) e salva em media/musicas/<nome>.mp3."""
    import yaml
    from musica_ia import gerar
    f = ROOT / "config" / "musicas.yaml"
    pedidos = yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else {}
    for nome, desc in (pedidos or {}).items():
        gerar(nome, desc)
    _git(["media"], "músicas dos reels")


def cmd_imagens():
    """Gera as imagens IA pedidas em config/imagens.yaml ({nome: prompt}) e salva em media/ia/<nome>.jpg (arte sob medida)."""
    import shutil
    import yaml
    from foto_ia import gerar, AMBIENTE
    f = ROOT / "config" / "imagens.yaml"
    pedidos = yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else {}
    for nome, prompt in (pedidos or {}).items():
        out = ROOT / "media" / "ia" / f"{nome}.jpg"
        if str(prompt).startswith("banco:"):  # foto real de banco (notícia não usa IA): 3 candidatas para escolher
            from news import stock_photos
            creditos = _load(ROOT / "media" / "ia" / "creditos.json", {})
            if any(k.startswith(nome + "-") for k in creditos):
                continue
            for n, (u, c) in enumerate(stock_photos(str(prompt)[6:].strip(), 6), 1):
                try:
                    import io
                    import requests
                    from PIL import Image
                    im = Image.open(io.BytesIO(requests.get(u, timeout=30, headers={"User-Agent": "guizo-bot/1.0 (instagram.com/guizocascavel)"}).content)).convert("RGB")
                except Exception as e:
                    print("Foto de banco falhou:", str(e)[:100])
                    continue
                if min(im.size) >= 700:
                    im.thumbnail((2200, 2200))
                    im.save(ROOT / "media" / "ia" / f"{nome}-{n}.jpg", quality=90)
                    creditos[f"{nome}-{n}"] = c
                    print("Foto de banco:", nome, n, c)
            _save(ROOT / "media" / "ia" / "creditos.json", creditos)
            continue
        if out.exists():
            continue
        p = gerar(prompt, "4:5", AMBIENTE)
        if p:
            shutil.copy(p, out)
            print("Imagem:", out.name)
    from news import baixa_banco
    baixa_banco()
    for velha in (ROOT / "media" / "ia").glob("bc_*.jpg"):  # candidatas do teste de 27/12 que não foram escolhidas
        velha.unlink()
    _git(["media"], "imagens sob medida")


def cmd_teste_telegram():
    """Teste do envio do reel pro Telegram: lê o /start, diz qual bot é e manda a última prévia de reel."""
    import radar
    if not radar.ativo():
        print("Sem TELEGRAM_TOKEN nos secrets.")
        return
    me = radar.tg("getMe") or {}
    print("Bot:", "@" + str(me.get("username")))
    print("inbox ->", radar.inbox())
    _git(["state"], "telegram")
    if not radar.tem_chat():
        print("Ainda sem chat: o bot não recebeu nenhuma mensagem. Mande /start para @" + str(me.get("username")))
        return
    v = ROOT / "media" / "preview" / "slide1.mp4"
    leg = (ROOT / "media" / "preview" / "legenda.txt")
    capas = sorted((ROOT / "media").glob("*/*-capa-reel/capa_01.jpg"))
    ok = radar.enviar_reel(v, capas[-1] if capas else None, leg.read_text(encoding="utf-8") if leg.exists() else "teste", "TESTE")
    print("Teste do reel no Telegram:", "chegou" if ok else "falhou")


def _foto_dica(r: dict):
    """(bytes, crédito) da foto do reel de serviço: a do post; sem ela, a do nosso banco sobre o assunto."""
    from news import banco_fotos
    u = str(r.get("img") or "")
    if u.startswith("file:"):  # imagem gerada em outra rodada: o caminho muda, o arquivo está em media/
        p = ROOT / "media" / u.split("/media/", 1)[-1]
        u = p.as_uri() if p.exists() else ""
    for foto, cred in ([(u, r.get("credit", ""))] if u and u != "None" else []) + banco_fotos(f"{r.get('titulo', '')} {r.get('legenda', '')}")[:3]:
        b = _baixa_foto(foto)
        if b and min(b[1], b[2]) >= 600:
            if foto.startswith("file:"):
                from urllib.parse import unquote, urlparse
                return Path(unquote(urlparse(foto).path)).read_bytes(), cred
            import requests
            return requests.get(foto, timeout=25, headers={"User-Agent": "Mozilla/5.0", "Referer": foto}).content, cred
    return None, ""


NOTICIA_RUIM = re.compile(r"falt(a|ou)|sem [aá]gua|sem luz|reclam|problema|den[uú]ncia|mort|morre|acident|batida|preso|pris[aã]o|crime|golpe|greve|atras|fila de|protest|multa|interdi|alag|temporal|cancel|investiga|irregular|buraco|risco|perig", re.I)


def _perfil_da_colab(data: dict, hist: list, cfg: dict) -> str:
    """Perfil que vai receber o convite, sabido antes de desenhar. Notícia ruim não leva a cara de ninguém."""
    if data.get("tipo") not in ("CIDADE", "NOVIDADE", "EVENTO") or NOTICIA_RUIM.search(f"{plain_t(data.get('titulo', ''))} {str(data.get('legenda', ''))[:400]}"):
        return ""
    citados = data.get("colab") or data.get("marcar") or [data.get("perfil_instagram", "")]
    citados = [citados] if isinstance(citados, str) else citados
    fora = set(cfg.get("sem_convite") or [])
    return next((p for c in citados if c and (p := c.strip().lstrip("@").lower()) not in fora), "") or _parceiro(data, hist, cfg)


def _parceiro(data: dict, hist: list, cfg: dict) -> str:
    """Perfil oficial para convidar em colab quando o post não citou nenhum @. Só notícia boa; 1 convite por semana para cada perfil."""
    txt = f"{plain_t(data.get('titulo', ''))} {data.get('subtitulo', '')} {data.get('onde', '')}"
    if data.get("tipo") not in ("CIDADE", "NOVIDADE", "EVENTO") or NOTICIA_RUIM.search(txt + " " + str(data.get("legenda", ""))[:400]):
        return ""
    corte = datetime.now(BRT) - timedelta(days=7)
    recentes = {c for h in hist if (_quando(h.get("quando")) or corte) > corte for c in (h.get("convites") or [])}
    import metricas
    ignora = {u for u, (a, n) in metricas.quem_aceita().items() if n >= 4 and not a}  # 4 convites sem aceite: para de insistir
    for p in cfg.get("parceiros") or []:
        if re.search(p["termos"], txt, re.I) and p["perfil"] not in recentes | ignora:
            return p["perfil"]
    return ""


def cmd_reel_dica():
    """Reel de serviço do dia: a melhor notícia de cidade das últimas 30 h em 12 segundos. O de agenda tem o pior alcance da
    página (mediana 50); o de um assunto só fez 170 (cratera, dez/2026). Não sai se já teve reel hoje ou se a fila tem um."""
    from reel import make_reel_dica
    from writer import roteiro_dica
    agendas = _load(AGENDAS, [])
    if not DRY and any(h.get("reel") and _foi_hoje(h.get("quando")) for h in agendas):
        print("Já saiu reel hoje.")
        return
    hoje = datetime.now(BRT).strftime("%Y-%m-%d")
    if not DRY and any('"so_reel": true' in x.read_text(encoding="utf-8") and hoje in x.read_text(encoding="utf-8") for x in (ROOT / "config" / "fila").glob("*.json")):
        print("A fila tem reel pronto para hoje: não faço outro.")
        return
    hist = _load(HISTORY, [])
    prio = {"CIDADE": 0, "NOVIDADE": 1, "ALERTA": 2, "CLIMA": 3, "EVENTO": 4}
    limite = datetime.now(BRT) - timedelta(hours=30)
    cands = [h for h in hist if (h.get("reel") or {}).get("legenda") and not h.get("reel_dica") and h.get("tipo") in prio and (_quando(h.get("quando")) or limite) > limite]
    cands = [h for h in cands if h["tipo"] in ("CIDADE", "NOVIDADE") or _foi_hoje(h.get("quando"))]  # "hoje à noite" de ontem não serve
    for h in sorted(cands, key=lambda h: prio[h["tipo"]])[:3]:
        r = h["reel"]
        d = roteiro_dica(plain_t(h["titulo"]), r["legenda"], r.get("texto", ""))
        if not d:
            print("Sem informação que chegue para reel:", plain_t(h["titulo"]))
            continue
        foto, cred = _foto_dica(r)
        if not foto:
            print("Sem foto boa para reel:", plain_t(h["titulo"]))
            continue
        d.update(credito=cred, selo=str(r.get("selo") or "CASCAVEL")[:16])
        stamp = _stamp()
        nomes = load_cfg().get("musicas_reel") or []
        mus = [p for p in (ROOT / "media" / "musicas" / f"{n}.mp3" for n in nomes) if p.exists()]
        out = make_reel_dica(d, foto, ROOT / "media" / "reels" / f"{stamp}-dica.mp4", mus[len(agendas) % len(mus)] if mus else None)
        capa = ROOT / "media" / stamp[:6] / f"{stamp}-capa-dica.jpg"
        capa.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1.6", "-i", str(out), "-frames:v", "1", "-q:v", "3", str(capa)], check=True)
        cap = f"{str(d['legenda']).replace(chr(92) + 'n', chr(10))}\n\nSegue o @guizocascavel.\n\n{_tags(load_cfg(), [])}"[:2200]
        print("LEGENDA:\n" + cap)
        if DRY:
            _preview([out, capa], cap)
            return
        h["reel_dica"] = True
        _save(HISTORY, hist)
        agendas.append({"titulo": d["gancho"], "quando": stamp, "reel": True, "modo": "servico"})
        _save(AGENDAS, agendas[-100:])
        _push(f"reel de serviço {stamp}")
        time.sleep(8)
        from instagram import IG
        print("Reel de serviço publicado:", _publicar(lambda: IG().post_reel_file(out, cap, cover_url=_url(capa), ai_generated="(IA)" in str(cred)), AGENDAS, stamp))
        out.unlink(missing_ok=True)
        return
    MOTIVO.append("nenhuma notícia das últimas 30 h com informação que chegue para reel")


def cmd_reel():
    from reel import make_reel
    dia = datetime.now(BRT).weekday()
    dias = load_cfg().get("reel_dias")
    if dias is not None and dia not in dias and os.environ.get("REEL_FORCAR") != "1" and not DRY:
        print("Hoje não é dia de reel (config reel_dias).")
        return
    if (dia in (1, 2, 6) or os.environ.get("GUIZO_ORIGEM") == "dica") and os.environ.get("REEL_NORMAL") != "1":  # terça, quarta e domingo: reel de serviço com a notícia do dia
        return cmd_reel_dica()
    falha = None
    # reel é SEMPRE agenda com vários eventos (segunda = semana, quinta = fim de semana, outros dias = hoje e amanhã)
    if os.environ.get("REEL_NORMAL") != "1":
        try:
            if cmd_reel_agenda(semana={0: True, 3: False}.get(dia, "hoje_amanha")):
                return
        except Exception as e:
            print("Reel de agenda falhou:", e)
            _alerta_falha("reel", e)
            falha = e
    hist = _load(HISTORY, [])
    # reel de post único só se valer a pena: novidade/bombou com FOTO REAL (nada de foto ilustrativa,
    # nada de evento/promo que já saiu no feed e no story, nada de polícia/alerta)
    def _vale(h):
        r = h["reel"]
        q = _quando(h.get("quando"))  # só post do próprio dia (até 20h atrás): reel de assunto de ontem é notícia velha
        novo = bool(q) and datetime.now(BRT) - q < timedelta(hours=20)
        return (novo and r.get("tipo") in ("NOVIDADE", "BOMBOU") and r.get("img")
                and not str(r.get("credit", "")).lower().startswith("foto ilustrativa"))
    pend = [h for h in hist if h.get("reel") and not h["reel"].get("feito") and _vale(h)]
    if not pend:
        print("Sem agenda e sem post que mereça reel: hoje não sai reel.")
        if falha and not DRY:  # não é "não tinha assunto", é erro: marca como falho para o fiscal tentar de novo
            raise falha
        return
    h = pend[-1]
    r = dict(h["reel"])
    narrar = r.get("narrar", True) if random.random() > 0.2 else not r.get("narrar", True)
    out = ROOT / "media" / "reels" / f"{h['quando']}.mp4"
    make_reel(r, out, narrar=narrar, seed=len(hist) * 7 + 3)
    if DRY:
        _preview([out], r.get("legenda", ""))
        return
    h["reel"]["feito"] = True
    _save(HISTORY, hist)
    from instagram import IG
    capa = _capa_reel(r.get("titulo", h["titulo"]), _stamp(), img=r.get("img"), credit=r.get("credit", ""), selo=r.get("selo", ""))
    if _reel_manual(out, r.get("legenda", h["titulo"]), r.get("titulo", h["titulo"]), capa):
        out.unlink(missing_ok=True)
        _push("reel mandado no telegram")
        return
    print("Reel publicado:", IG().post_reel_file(out, r.get("legenda", h["titulo"]), cover_url=capa, ai_generated=bool(__import__("reel").LAST_CAPA.get("ia"))))
    out.unlink(missing_ok=True)
    _push("reel publicado")


def cmd_story():
    q = _load(QUEUE, [])
    if q and not _story_do_feed():  # fila = repost de post do feed: não sai mais (story só exclusivo)
        q = []
        _save(QUEUE, q)
    # fila antiga: story já sai junto com o post; o que ficou na fila de antes (layout velho, assunto que já passou) é descartado
    def _recente(it):
        m = re.search(r"(\d{8})-(\d{4})", str(it.get("file", "")))
        if not m:
            return False
        t = _quando(f"{m.group(1)}-{m.group(2)}")
        return bool(t) and datetime.now(BRT) - t < timedelta(hours=6)
    velhos = [it for it in q if not _recente(it)]
    if velhos:
        q = [it for it in q if _recente(it)]
        _save(QUEUE, q)
        print(f"{len(velhos)} story(s) velho(s) descartado(s) da fila.")
    if not q:
        agora = datetime.now(BRT)
        # 21:10 de domingo a quinta: stories "Amanhã em Cascavel" (sexta e sábado já têm o "Hoje em" de manhã)
        ja = any(_foi_hoje(h.get("quando")) and h.get("modo") in ("hoje_amanha", "True") for h in _load(AGENDAS, []))
        if agora.hour >= 18 and agora.weekday() not in (4, 5) and not ja:
            print("Fila vazia: stories do que rola amanhã.")
            return cmd_semana(amanha=True)
        print("Fila de stories vazia.")
        return
    item = q.pop(0)
    if DRY:
        print("DRY_RUN story:", item)
        return
    _save(QUEUE, q)
    _push("story publicado")
    from instagram import IG
    print("Story publicado:", IG().post_story(_url(ROOT / item["file"])))


def _noite_especial(agora=None):
    """Véspera de Natal e virada: na manhã do dia, a resposta de "vai chover?" com a previsão mais nova.
    31/12: o post da véspera ficou no ar com um número que já tinha mudado, e ninguém avisava."""
    from weather import alerta_inmet, noite
    agora = agora or datetime.now(BRT)
    quando = {"12-24": "na véspera de Natal", "12-31": "na virada"}.get(f"{agora:%m-%d}")
    n = noite(f"{agora:%Y-%m-%d}") if quando else {}
    if not n:
        return None
    p = n["prob"]
    try:  # com aviso valendo, mesmo o amarelo, a resposta não pode soar como garantia
        a = alerta_inmet(minimo=6)
    except Exception as e:
        print("Aviso do Inmet não leu:", str(e)[:100])
        a = None
    tem = bool(a and re.search(r"tempestade|chuva|vendaval", a["tipo"], re.I))
    return {"quando": quando, "prob": p, "temp": n.get("temp"), "hora": agora.hour,
            "aviso": "Mas tem aviso de temporal do Inmet pra hoje. Olho no céu." if tem and p < 70 else "",
            "resposta": "Tudo indica que sim" if p >= 70 else "Pode ser que sim" if p >= 40 else "Chance pequena"}


def cmd_clima():
    """07:10. Segunda: stories "A semana em Cascavel". Todo dia: story do tempo só se o clima fugir do normal."""
    import art
    from weather import today
    try:  # métricas: 1x por dia, de manhã. Não pode derrubar o clima.
        cmd_metricas()
    except Exception as e:
        print("Métricas falharam:", str(e)[:300])
    if datetime.now(BRT).weekday() == 0:
        try:
            cmd_semana()
        except Exception as e:  # a agenda não pode derrubar o clima
            print("Semana falhou:", e)
            _alerta_falha("semana", e)
    w = today()
    print("Clima:", w)
    noite_e = None if w.get("extremo") else _noite_especial()
    if not w.get("extremo") and not noite_e and not os.environ.get("FORCAR_CLIMA"):
        print("Tempo normal hoje: sem story de clima.")
        return
    stamp = _stamp()
    f = art.shoot([art.story_noite(noite_e) if noite_e else art.story_weather(w)], ROOT / "media" / stamp[:6] / f"{stamp}-clima", "clima", h=1920)[0]
    if DRY:
        _preview([f], json.dumps(noite_e or w, ensure_ascii=False))
        return
    _push(f"clima {stamp}")
    from instagram import IG
    print("Story do clima publicado:", IG().post_story(_url(f)))


DIAS_PT = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def _semana():
    now = datetime.now(BRT)
    seg = now - timedelta(days=now.weekday())
    dom = seg + timedelta(days=6)
    return (f"semana de segunda {seg.day:02d}/{seg.month:02d} a domingo {dom.day:02d}/{dom.month:02d}",
            f"{seg.day:02d}/{seg.month:02d} a {dom.day:02d}/{dom.month:02d}")


PLANTAO = ROOT / "state" / "plantao.json"


def _casas_recentes(hist: list, dias: int = 7) -> set[str]:
    """Casas (dos perfis de eventos) que já apareceram no feed nos últimos `dias`: o destaque escolhe OUTRA.
    Pedido do Rafael (21/12): "sempre Hooligans, Bielle"... A palavra-chave sai do @ (hooligansrock -> hooligans)."""
    perfis = load_cfg().get("eventos_perfis") or []
    chave = {}
    agregadores = {"tour.cascavel", "rolezandocascavel", "cascavel_prefa", "visitecascavel", "baladascascavelense", "aciccascavel", "culturacascavel", "transitar_cascavel"}
    for p in perfis:
        if p in agregadores:  # página que divulga de tudo, não é uma casa
            continue
        k = re.sub(r"(cascavel|oficial|club|pub|rock|bar|pr)$", "", p.replace(".", "").replace("_", "").lower())
        k = re.sub(r"(cascavel|oficial|club|pub|rock|bar|pr)$", "", k) or p
        if len(k) >= 5:
            chave[p] = k
    limite = datetime.now(BRT) - timedelta(days=dias)
    vistas = set()
    for h in hist:
        q = _quando(h.get("quando"))
        if not q or q < limite:
            continue
        r = h.get("reel") or {}
        txt = f"{h.get('titulo', '')} {r.get('onde', '')} {r.get('legenda', '')}".lower().replace(".", "").replace("_", "")
        vistas |= {k for p, k in chave.items() if k in txt or p.replace(".", "").replace("_", "") in txt}
    return vistas


def cmd_destaque():
    """11:40: um evento específico que vem aí, com foto real (divulgação de verdade). Sem evento bom, vira post normal."""
    from events import read_sources
    from news import event_photo
    from writer import evento_destaque
    cfg = load_cfg()
    hist = _load(HISTORY, [])
    if _postou_ha_pouco() and AUTOMATICO:
        print("Já saiu post agora há pouco (horário atrasado do GitHub): não repito.")
        return
    if AUTOMATICO and (vez := _cede_pra_fila()):
        print("A fila tem post perto deste horário, cedo a vez:", vez)
        return
    if _dia_cheio():
        print("Teto de posts do dia atingido: sem destaque hoje.")
        return
    if AUTOMATICO and fiscal.propaganda(ROOT)[0] >= 2:
        print("Dois dos últimos três posts divulgaram negócio: no lugar do destaque vai notícia.")
        return cmd_post()
    srcs = read_sources()
    hoje = datetime.now(BRT).date()
    dono = [e for e in cfg.get("eventos_dono", []) if str(e.get("ate", "9999-12-31")) >= hoje.isoformat()]
    if dono:  # eventos que você mandou (chat, Telegram): entram primeiro
        srcs.insert(0, {"fonte": "dono da página", "url": "", "imagens": [],
                        "texto": "\n".join(f"- {e['nome']}: {e.get('info', '')} (perfil: @{e.get('perfil', '')})" for e in dono)})
    # todo post dos últimos 14 dias, de qualquer tipo (o Zoo saiu como NOVIDADE e voltou como EVENTO no dia seguinte)
    limite = datetime.now(BRT) - timedelta(days=14)
    feitos = [h["titulo"] for h in hist if (_quando(h.get("quando")) or limite) >= limite or h.get("tipo") == "EVENTO"] + _titulos_da_fila()
    casas = _casas_recentes(hist)
    if casas:  # tira das fontes os eventos das casas que já saíram no feed esta semana (variedade)
        print("Casas que já apareceram nesta semana (fora do destaque):", ", ".join(sorted(casas)))
        for s_ in srcs:
            if s_.get("fonte") == "dono da página":
                continue
            s_["texto"] = "\n".join(l for l in s_.get("texto", "").split("\n") if not any(c in l.lower() for c in casas))
            s_["imagens"] = [im for im in s_.get("imagens", []) if not any(c in str(im.get("t", "")).lower() for c in casas)]
    d = datetime.now(BRT)
    for _ in range(2):  # a IA às vezes volta num assunto que já saiu: avisa qual foi e pede outro, uma vez
        data = evento_destaque(srcs, feitos, f"{DIAS_PT[d.weekday()]} {d.day:02d}/{d.month:02d}/{d.year}")
        rep = _assunto_repetido(data["titulo"], hist) if data and data.get("titulo") else ""
        if not rep:
            break
        print("Destaque repetido:", plain_t(data["titulo"]), "| já saiu:", rep)
        feitos.append(f"{plain_t(data['titulo'])} (JÁ SAIU, escolha OUTRO evento)")
        data = None
    from writer import sem_confirmacao
    if data and sem_confirmacao(f"{data.get('titulo', '')} {data.get('legenda', '')}"):
        print("Destaque é de evento sem confirmação: não publica.")
        data = None
    if not data:
        print("Sem evento bom para destacar: vai post normal.")
        return cmd_post()
    if not data.get("img"):
        nome = data["titulo"].replace("*", "")
        data["img"], data["credito"] = event_photo(nome)
    data["auto"] = True  # escolhido pelo robô (não é pronto.json do Rafael): o portão de qualidade pode trocar a capa
    cmd_post(pronto=data)


def _hora_chegou(data):
    """publicar_em: 'AAAA-MM-DDTHH:MM' (horário de Brasília). Sem o campo, publica na hora."""
    q = data.get("publicar_em")
    if not q or DRY:  # no teste (dry run) gera a prévia na hora
        return True
    try:
        return datetime.now(BRT) >= datetime.fromisoformat(q).replace(tzinfo=BRT)
    except ValueError:
        return True


def _agendados():
    """Chamado pelo plantão (de hora em hora): publica o que está agendado e já chegou a hora."""
    if _proximo_da_fila():  # um por rodada: dois agendados no mesmo minuto não saem grudados
        _tenta_agendado("pronto", cmd_pronto)
    f = ROOT / "config" / "reel_pronto.json"
    if f.exists():
        try:
            if _hora_chegou(json.loads(f.read_text(encoding="utf-8"))):
                print("Agendado chegou a hora: reel_pronto.json")
                cmd_reel_pronto()
        except Exception as e:
            print("Agendado falhou: reel_pronto.json", e)
            _alerta_falha("reel_pronto.json", e)


def _tenta_agendado(nome, fn):
    try:
        print("Agendado chegou a hora:", nome)
        fn()
    except Exception as e:
        print("Agendado falhou:", nome, e)
        _alerta_falha(nome, e)


def _proximo_da_fila():
    """Arquivo do post agendado que já pode sair: config/pronto.json ou config/fila/*.json (o mais antigo primeiro)."""
    agora = datetime.now(BRT)
    return next((f for quando, f in fiscal.fila(ROOT) if DRY or (agora >= quando and not fiscal.segura_propaganda(_load(f, {}), ROOT, agora))), None)


def cmd_reel_pronto():
    """Reel montado à mão em config/reel_pronto.json (gancho, periodo, eventos com foto ou link da matéria),
    animado no Remotion. Sai com story da lista em seguida. Aceita publicar_em."""
    import art
    from reel import make_reel_remotion
    from news import og_image
    f = ROOT / "config" / "reel_pronto.json"
    if not f.exists():
        print("Nada em config/reel_pronto.json.")
        return
    d = json.loads(f.read_text(encoding="utf-8"))
    if not _hora_chegou(d):
        print("reel_pronto agendado para", d.get("publicar_em"), "- ainda não.")
        return
    cfg = load_cfg()
    from news import event_photo, wiki_photo
    for e in d["eventos"]:
        if not e.get("img") and e.get("img_de"):  # foto da matéria sobre o item
            e["img"] = og_image(e["img_de"])
        if not e.get("img"):
            e["img"], e["credito"] = event_photo(e["nome"])
        if not e.get("img") and e.get("foto_busca"):
            e["img"], e["credito"] = wiki_photo(e["foto_busca"])
    stamp = _stamp()
    out = ROOT / "media" / "reels" / f"{stamp}-pronto.mp4"
    make_reel_remotion(d["gancho"], d.get("periodo", ""), d["eventos"], out, seed=int(stamp[-4:]),
                       animada=bool(d.get("animada")), min_fotos=int(d.get("min_fotos", 3)), capa_busca=d.get("capa_busca", ""))
    if d.get("story_post"):  # reel de um lugar/evento só: story com foto e @ marcado, em vez da grade
        sp = d["story_post"]
        html_ = art.story_from("photo", sp, sp.get("img"), sp.get("credito", ""))
    else:
        html_ = art.agenda_grade(d.get("titulo_story", d["gancho"]), d.get("periodo", ""), d["eventos"], h=1920)
    story = art.shoot([html_], ROOT / "media" / stamp[:6] / f"{stamp}-reel-story", "story", h=1920)[0]
    caption = f"{d['legenda']}\n\n{_tags(cfg, d.get('hashtags', []))}"[:2200]
    print("LEGENDA:\n" + caption)
    if DRY:
        _preview([out, story], caption)
        return
    from instagram import IG
    ig = IG()
    capa = _capa_reel(d.get("capa_titulo") or d["gancho"], stamp, periodo=d.get("periodo", ""))
    print("Reel publicado:", ig.post_reel_file(out, caption, ai_generated=bool(d.get("ia")), colab=d.get("colab"),
                                                 thumb_offset=d.get("capa_ms", 2400), cover_url=capa, musica=_musica_ig(out, bool(d.get("animada")), int(stamp[-4:]))))
    f.unlink()  # só apaga depois que o reel saiu (se falhar, dá pra rodar de novo)
    _git(["media", "state", "config"], f"reel pronto {stamp}")
    out.unlink(missing_ok=True)
    time.sleep(20)
    print("Story do reel:", ig.post_story(_url(story)) if _story_do_feed() else "não (story só exclusivo; o Rafael reposta o feed na mão)")


def _reserva(raiz=ROOT, hoje=None):
    """Post útil guardado em config/reserva/*.json para dia sem notícia boa. valido_ate é obrigatório; valido_de é opcional."""
    hoje = hoje or datetime.now(BRT).date().isoformat()
    ok = []
    for f in sorted((raiz / "config" / "reserva").glob("*.json")):
        d = _load(f, None)
        if isinstance(d, dict) and not d.get("rascunho") and str(d.get("valido_de", "")) <= hoje <= str(d.get("valido_ate", "")):
            ok.append((str(d["valido_ate"]), f))  # o que vence primeiro sai primeiro
    return min(ok)[1] if ok else None


def _reserva_sem_ia():
    """A IA parou (sem crédito ou chave): em vez de a página sumir por 4 dias (17 a 21/12), sai 1 post da reserva por dia."""
    try:
        if _posts_hoje() == 0 and not _feed_fechado() and not _silencio():
            f = _reserva()
            if f:
                print("Sem IA: publico da reserva", f.name)
                cmd_pronto(f)
    except Exception as e:
        print("Reserva sem IA falhou:", str(e)[:200])


def _imagens_faltando(d: dict, raiz=None) -> list:
    """Imagens deste repositório citadas num post da fila que não estão aqui (envio pela metade: aconteceu em 30 e 31/12)."""
    raiz = raiz or ROOT
    citadas = [str(s) for s in (d.get("slides") or [])] + [str(d[k]) for k in ("arte", "video", "capa_img") if d.get(k)]
    locais = [s.split("/main/", 1)[1] if "/main/" in s else s for s in citadas if "/main/" in s or not s.startswith("http")]
    return [p for p in locais if not (raiz / p).exists()]


def _confere_fila():
    """1x por dia: avisa o dono e a equipe se algum post dos próximos 3 dias está com imagem faltando."""
    ate = datetime.now(BRT) + timedelta(days=3)
    ruins = {f.name: falta for q, f in fiscal.fila(ROOT) if q <= ate and (falta := _imagens_faltando(_load(f, {})))}
    if ruins:
        _avisa("⚠️ Post da fila com imagem faltando: " + "; ".join(f"{n} ({len(v)})" for n, v in ruins.items()))
    print("Fila conferida:", ruins or "nenhuma imagem faltando")


def cmd_pronto(f=None):
    """Publica o próximo post escrito à mão (config/pronto.json ou config/fila/*.json com publicar_em) e apaga o arquivo."""
    f = f or _proximo_da_fila()
    if not f:
        print("Nenhum post agendado para agora. Na fila:", [f"{q:%d/%m %H:%M} {x.name}" for q, x in fiscal.fila(ROOT)])
        return
    print("Post agendado:", f.name)
    data = json.loads(f.read_text(encoding="utf-8"))
    data.setdefault("used", [])
    if not _hora_chegou(data):
        print("pronto.json agendado para", data.get("publicar_em"), "- ainda não.")
        return
    if not DRY and (falta := _imagens_faltando(data)):
        print("Imagem faltando no repositório, não publico:", falta)
        _avisa(f"⚠️ \"{data.get('titulo')}\" não saiu: faltam {len(falta)} imagem(ns) no repositório.")
        return
    if data.get("so_reel"):  # reel de serviço já renderizado (mp4 em media/reels), com capa própria
        video, capa = ROOT / data["video"], data.get("capa_img")
        cap = data.get("legenda", "") + "\n\n" + " ".join("#" + h.lstrip("#") for h in data.get("hashtags", []))
        if not video.exists():
            print("Reel pronto sem o vídeo:", data["video"])
            _avisa(f"⚠️ O reel \"{data.get('titulo')}\" da fila está sem o vídeo e não saiu.")
            f.unlink()
            _git(["config"], "reel sem vídeo")
            return
        if DRY:
            _preview([video] + ([ROOT / capa] if capa else []), cap)
            return
        from instagram import IG
        mid = IG().post_reel_file(video, cap[:2200], cover_url=_url(ROOT / capa) if capa else None, ai_generated=bool(data.get("ia")), colab=data.get("colab") or None)
        print("Reel de serviço publicado:", mid)
        hist = _load(AGENDAS, [])
        hist.append({"titulo": data.get("titulo", "reel"), "quando": _stamp(), "reel": True, "modo": "servico", "mid": mid})
        _save(AGENDAS, hist[-100:])
        f.unlink()
        video.unlink(missing_ok=True)
        _git(["config", "state", "media"], "reel de serviço publicado")
        return
    if data.get("so_story"):  # só um story (ex.: chamada de última hora)
        import art
        stamp = _stamp()
        out = ROOT / "media" / stamp[:6] / f"{stamp}-story"
        if data.get("arte") and (ROOT / data["arte"]).exists():  # story já desenhado (ex.: IPVA vence hoje)
            if DRY:
                _preview([ROOT / data["arte"]], "")
                return
            f.unlink()
            _git(["config"], f"story {stamp}")
            from instagram import IG
            print("Story pronto publicado:", IG().post_story(_url(ROOT / data["arte"])))
            return
        if data.get("img") and not data.get("confronto"):  # story com a foto do post e o @ do parceiro escrito
            data.setdefault("tipo", "NOVIDADE")
            html_ = art.story_from("photo", data, data["img"], data.get("credito", ""))
        else:
            html_ = art.cover_versus(data, h=1920) if data.get("confronto") else art.cover_text(data, h=1920)
        st = art.shoot([html_], out, "story", h=1920)[0]
        if DRY:
            _preview([st], "")
            return
        f.unlink()
        _git(["media", "state", "config"], f"story {stamp}")
        from instagram import IG
        print("Story publicado:", IG().post_story(_url(st)))
        return
    if data.get("slides"):  # carrossel com arte pronta (feita sob medida, ex.: colab com o 500): publica como está
        cap = data.get("legenda", "")
        if data.get("hashtags"):
            cap += "\n\n" + " ".join("#" + h.lstrip("#") for h in data["hashtags"])
        if DRY:
            _preview([], cap)
            print("Slides:", data["slides"])
            return
        from instagram import IG
        mid = IG().post_carousel(data["slides"], cap[:2200], ai_generated=bool(data.get("ia")),
                                 marcar=data.get("marcar") or None, colab=data.get("colab") or None)
        print("Carrossel pronto publicado:", mid)
        if data.get("ultimo_do_dia"):
            _save(FEED_FECHADO, {"dia": datetime.now(BRT).strftime("%Y-%m-%d")})
            print("Último post do dia: feed fechado até amanhã.")
        hist = _load(HISTORY, [])
        hist.append({"titulo": data.get("titulo", "carrossel pronto"), "tipo": data.get("tipo", "EVENTO"), "quando": _stamp(), "capa": "pronta", "mid": mid, "colab": bool(data.get("marcar") or data.get("colab")), "convites": data.get("colab") or [], **({"comercial": True} if fiscal.comercial(data) else {})})
        _save(HISTORY, hist[-300:])
        f.unlink()
        _git(["config", "state"], "pronto publicado")
        return
    if data.get("img_ia") and not data.get("img"):  # divulgação sem foto boa: imagem IA no padrão aprovado
        from foto_ia import ilustrativa
        data["img"], data["credito"] = ilustrativa(data["img_ia"])
        if data.get("fotos_extra_ia"):
            data["fotos_extra"] = [list(ilustrativa(p)) for p in data["fotos_extra_ia"]]
        if not data["img"]:
            print("Imagem IA do pronto não saiu; sigo sem foto.")
            data.pop("img")
    if data.get("substitui") and not DRY:  # refazendo um post apagado: tira o antigo do histórico
        hist = [h for h in _load(HISTORY, []) if h.get("titulo") != data["substitui"]]
        _save(HISTORY, hist)
    cmd_post(pronto=data)
    if not DRY:
        hist = _load(HISTORY, [])
        if hist and hist[-1].get("reel") and data.get("sem_reel", True) and data.get("tipo") != "EVENTO_REEL":
            hist[-1]["reel"]["feito"] = True  # divulgação do dia não vira reel à noite
            _save(HISTORY, hist)
        f.unlink()
        _git(["config", "state"], "pronto publicado")


QUENTE = re.compile(r"\bágua\b|sanepar|energia|copel|sem luz|apag[aã]|temporal|tempestade|granizo|vendaval|alag|enchente|enxurrada|árvore|"
                    r"interdi|bloque|desvio|congestion|inc[eê]ndio|explos|desab|cancel|adiad|adiament|suspens|remarcad|mudan[cç]a de data|greve|paralisa|"
                    r"\bfecha|encerra|morr|morte|grav[ei]|evacua|vazamento|surto|dengue|vacina|inaugur|abre as portas|estreia|gratuit|de graça|gr[aá]tis|prazo|"
                    r"[uú]ltimo dia|vagas|concurso|aeroporto|\bvoos?\b|ônibus|tarifa|reajust|aumento|recall|golpe|defesa civil|alerta", re.I)
ABRIU = re.compile(r"inaugura|abre as portas|nova (unidade|loja|sede)|novo endere[cç]o|estamos abertos|em breve em cascavel|abertura oficial", re.I)
SERIO = re.compile(r"sem [aá]gua|falta(m|r|rá)? (de )?[aá]gua|desabastec|sem (luz|energia)|falta(m|r|rá)? (de )?(luz|energia)|queda de energia|apag[aã]o|"
                   r"interdi(t|ç)|bloquead|cancelad|adiad|suspens[oa]|temporal|vendaval|granizo|alagad|alagament|evacua|vazamento|greve|golpe", re.I)
MUDOU = re.compile(r"cancel|adiad|adiament|remarcad|suspens|transferid|nova data|n[aã]o (vai|ir[aá]) (acontecer|ter)|mudan[cç]a de (data|local|hor)", re.I)


def _avisos_oficiais(horas):
    """Aviso na fonte, antes de virar notícia: perfis oficiais (config plantao_perfis) e casas com evento hoje ou amanhã, para
    pegar cancelamento e mudança (o do Livinho, em 28/12, foi o post que mais trouxe seguidor por pessoa alcançada)."""
    from news import key_for
    from radar import _discovery, _sem_permissao
    agora = datetime.now(BRT)
    if str(_load(ROOT / "state" / "radar.json", {}).get("pausado_ate", "")) > agora.strftime("%Y-%m-%d"):
        return []
    oficiais = list(load_cfg().get("plantao_perfis") or [])
    dias = {(agora + timedelta(days=d)).strftime("%Y-%m-%d") for d in (0, 1)}
    ev = _load(ROOT / "state" / "eventos_auto.json", {}).get("eventos", [])
    casas = [e["perfil"] for e in ev if isinstance(e, dict) and e.get("data") in dias and e.get("perfil")]
    alvos = {p: ("oficial", horas) for p in oficiais} | {p: ("casa", horas) for p in casas[:6] if p not in oficiais}
    for p, g, janela in _perfis_da_vez():
        alvos.setdefault(p, (g, max(horas, janela)))
    radar_st = _load(ROOT / "state" / "radar.json", {})
    invalidos, novos_inv, out = set(radar_st.get("invalidos", [])), set(), []
    for p, (grupo, janela) in alvos.items():
        if p in invalidos:
            continue
        try:
            posts = _discovery(p).get("media", {}).get("data", [])
        except Exception as e:
            print("[avisos] pulei", p, str(e)[:100])
            if "2207013" in str(e) or "invalid user id" in str(e).lower():  # perfil pessoal ou que mudou de @
                novos_inv.add(p)
            elif _sem_permissao(e):
                if '"code":190' in str(e).replace(" ", ""):  # 29/12: o acesso caiu de madrugada e ninguém foi avisado
                    _alerta_falha("ACESSO DO INSTAGRAM CAIU (token). Nenhum post sai até gerar outro", e)
                break
            continue
        for m in posts:
            t = " ".join((m.get("caption") or "").split())
            quando = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
            if not t or (agora - quando).total_seconds() > janela * 3600:
                continue
            if grupo in ("casa", "comercio") and not (MUDOU.search(t) or ABRIU.search(t)):
                continue
            pista = grupo == "noticia"
            out.append({"velha": False, "key": key_for(m["permalink"]), "title": t[:140], "summary": t[:700], "link": m["permalink"],
                        "source": f"@{p} ({'página de notícia: é pista, confirmar em outra fonte e reescrever' if pista else 'perfil oficial'})",
                        "trusted": not pista, "published": quando.isoformat(), **({} if pista else {"texto": t})})
    if novos_inv and not DRY:
        radar_st["invalidos"] = sorted(invalidos | novos_inv)
        _save(ROOT / "state" / "radar.json", radar_st)
    print(f"[avisos] {len(alvos)} perfis lidos, {len(out)} posts novos")
    return out


def _perfis_da_vez():
    """Rodízio de config/perfis.yaml: 8 de notícia e órgão público + 6 dos outros por olhada (poucos de cada vez para a Meta não estranhar)."""
    import yaml
    f = ROOT / "config" / "perfis.yaml"
    g = (yaml.safe_load(f.read_text(encoding="utf-8")) or {}) if f.exists() else {}
    a = [(p, k, 7) for k in ("oficial", "noticia") for p in g.get(k, [])]
    b = [(p, k, 18) for k in g if k not in ("oficial", "noticia") for p in g[k]]
    arq = ROOT / "state" / "perfis_vez.json"
    vez = _load(arq, {}).get("vez", 0)
    if not DRY:
        _save(arq, {"vez": vez + 1})
    lote = lambda l, n: [l[(vez * n + i) % len(l)] for i in range(min(n, len(l)))] if l else []
    return lote(a, 8) + lote(b, 6)


OFICIAL = re.compile(r"(^|\.)(sanepar\.com\.br|copel\.com|pr\.gov\.br|atende\.net|transitarcascavel\.com\.br|inmet\.gov\.br|gov\.br)$", re.I)


def _hora_da_caca(agora, st) -> bool:
    """1 busca à noite todo dia; no fim de semana, mais 1 de manhã. O Caçador agendado depende do PC do dono; este não."""
    vez = "noite" if 19 <= agora.hour < 22 else ("manha" if agora.weekday() >= 5 and 8 <= agora.hour < 12 else "")
    return bool(vez) and f"{agora:%Y-%m-%d}-{vez}" not in (st.get("cacadas") or [])


def _caca_na_web(agora, st, hist) -> list:
    """Pistas da busca na web que o código conseguiu CONFIRMAR: páginas abertas agora, que falam de Cascavel,
    em 2 sites diferentes ou em 1 página oficial."""
    from urllib.parse import urlparse
    from news import article_text, key_for
    from writer import cacar_avisos
    vez = "noite" if agora.hour >= 19 else "manha"
    st["cacadas"] = ((st.get("cacadas") or []) + [f"{agora:%Y-%m-%d}-{vez}"])[-10:]
    out = []
    for p in cacar_avisos([plain_t(h.get("titulo", "")) for h in hist]):
        lidos = {}
        for u in [str(x) for x in p["links"] if str(x).startswith("http")][:3]:
            dono = re.sub(r"^www\.", "", urlparse(u).netloc.lower())
            t = article_text(u) if dono not in lidos else ""
            if len(t) >= 300 and "cascavel" in t.lower() and not re.search(r"cascavel\W{1,3}(ce|ceará)\b", t, re.I):
                lidos[dono] = (u, t)
        if len(lidos) < 2 and not any(OFICIAL.search(x) for x in lidos):
            print("Caçador: pista sem confirmação, fica fora:", str(p["titulo"])[:90], "| abriu:", list(lidos))
            continue
        if _repetido(p["titulo"], hist, 3):
            continue
        u, t = next(iter(lidos.values()))
        out.append({"velha": False, "key": key_for(u), "title": str(p["titulo"])[:140], "summary": str(p.get("resumo", ""))[:700], "link": u,
                    "source": " + ".join(lidos), "trusted": True, "published": agora.isoformat(), "texto": "\n\n".join(x[1][:5000] for x in lidos.values())})
    print("Caçador da nuvem:", len(out), "aviso(s) confirmado(s)")
    return out


def _fila_de_hoje(agora):
    """Quantos posts de feed com hora marcada ainda vão sair hoje."""
    return sum(1 for q, f in fiscal.fila(ROOT) if q > agora and q.date() == agora.date()
               and not _load(f, {}).get("so_story") and not _load(f, {}).get("so_reel"))


def cmd_plantao():
    """De hora em hora (6h–23h): se acontecer algo urgente, posta na hora, fora da grade (com limite por dia)."""
    from writer import plantao
    agora = datetime.now(BRT)
    if _silencio() and not DRY:
        print("Plantão: horário de silêncio (0h às 7h). Nada é marcado como visto; a rodada das 7h57 pega o que aconteceu.")
        return
    st = _load(PLANTAO, {"vistos": [], "dia": "", "hoje": 0})
    try:  # olha tudo o que saiu desde a última olhada: com janela fixa de 4 h, o que saía num buraco do GitHub sumia (28/12)
        parado = (agora - datetime.fromisoformat(st["ultima"])).total_seconds() / 3600
    except (KeyError, ValueError, TypeError):
        parado = 3
    janela = min(14, max(4, parado + 1))
    if not DRY:
        st["ultima"] = agora.isoformat(timespec="seconds")
        _save(PLANTAO, st)
        _git(["state/plantao.json"], "plantão: olhando")  # já grava: se a rodada parar no meio, o fiscal não chama de novo em seguida
        _agendados()
        # o GitHub às vezes pula as rodadas marcadas (23/12: o post das 8h10 e o destaque das 11h40 não rodaram).
        # Se passou do meio-dia e o feed ainda está vazio hoje, o plantão (que roda toda hora) faz o post do dia.
        if agora.hour >= 12 and _posts_hoje() == 0 and not _feed_fechado():
            print("Plantão: nenhum post hoje até agora; faço o do dia.")
            os.environ["GUIZO_SEM_DESTAQUE"] = "1"
            try:
                cmd_destaque()
            except Exception as e:
                print("Post do dia pelo plantão falhou:", str(e)[:200])
        if agora.hour >= 9 and not _feed_fechado():  # alerta que saiu depois do post da manhã
            try:
                if cmd_alerta():
                    return
            except Exception as e:
                print("Alerta do Inmet falhou no plantão:", str(e)[:200])
    st = _load(PLANTAO, {"vistos": [], "dia": "", "hoje": 0})
    if st.get("dia") != agora.strftime("%Y-%m-%d"):
        st.update(dia=agora.strftime("%Y-%m-%d"), hoje=0)
    items = [i for i in collect(max_age_h=janela) + _avisos_oficiais(janela) if i["key"] not in st["vistos"] and not i.get("velha")]
    if not DRY and _hora_da_caca(agora, st):
        try:
            items += [i for i in _caca_na_web(agora, st, _load(HISTORY, [])) if i["key"] not in st["vistos"]]
        except Exception as e:
            print("Caçador da nuvem falhou:", str(e)[:200])
    st["vistos"] = (st["vistos"] + [i["key"] for i in items])[-1500:]
    _save(PLANTAO, st)
    _git(["state"], "plantão")  # guarda o que já foi visto e o limite do dia entre uma rodada e outra
    if not items or st["hoje"] >= load_cfg().get("plantao_limite_dia", 3):
        print("Plantão: nada novo." if not items else "Plantão: limite do dia atingido.")
        return
    items = [i for i in items if QUENTE.search(f"{i['title']} {i['summary']}")]  # só paga a IA quando tem cara de aviso ou novidade
    if not items:
        print("Plantão: notícia nova tem, mas nenhuma com cara de aviso ou novidade.")
        return
    hist = _load(HISTORY, [])
    hoje = [f"{h['quando'][9:11]}:{h['quando'][11:13]} UTC — {h['titulo']}" for h in hist
            if h.get("quando", "").startswith(datetime.now(timezone.utc).strftime("%Y%m%d"))]
    r = plantao(items, hoje)
    print("Plantão:", r)
    if not r.get("urgente") and (serios := [i for i in items if SERIO.search(i["title"])][:12]):
        r = plantao(serios, hoje, leve=False)  # segunda opinião, da IA melhor, só para o que costuma ser aviso de verdade
        print("Plantão, segunda opinião:", r)
        items = serios
    if not r.get("urgente"):
        return
    sel = [items[i] for i in r.get("indices", []) if 0 <= i < len(items)]
    if not sel:
        return
    if _feed_fechado():
        print("Plantão: tinha urgente, mas o feed foi fechado hoje pelo Rafael. Aviso no Telegram em vez de postar.")
        _avisa("🚨 O plantão achou algo urgente, mas o feed está fechado hoje: " + "; ".join(i["title"][:90] for i in sel[:2]))
        return
    if r.get("categoria") == "novidade" and _posts_hoje() + _fila_de_hoje(agora) >= LIMITE_FEED:
        print("Plantão: é novidade, não aviso, e o dia já está cheio. Fica para o próximo horário de post.")
        return
    antes = _posts_hoje()
    cmd_post(itens_forcados=sel, urgente=r.get("modo", "novo"))
    if _posts_hoje() > antes:  # só gasta a vaga se saiu post (28/12: o redator recusou e a vaga foi embora)
        st["hoje"] += 1
        _save(PLANTAO, st)
        _git(["state"], "plantão: urgente")


def cmd_hoje():
    """Sábado e domingo de manhã: o que tem pra fazer HOJE em Cascavel, em stories."""
    cmd_semana(hoje=True)


def cmd_semana(hoje=False, amanha=False):
    """Segunda de manhã: o que vai ter na semana, em stories (fica no destaque A SEMANA, que você fixa na mão)."""
    import art
    from events import read_sources
    from writer import write_agenda
    hist = _load(AGENDAS, [])
    periodo_ia, periodo_arte = _semana()
    if hoje:
        d = datetime.now(BRT)
        periodo_ia = f"hoje, {DIAS_PT[d.weekday()]} {d.day:02d}/{d.month:02d} (só eventos de hoje, inclusive à noite)"
        periodo_arte = f"{DIAS_PT[d.weekday()]}, {d.day:02d}/{d.month:02d}"
    if amanha:
        d = datetime.now(BRT) + timedelta(days=1)
        periodo_ia = f"amanhã, {DIAS_PT[d.weekday()]} {d.day:02d}/{d.month:02d} (só eventos desse dia)"
        periodo_arte = f"{DIAS_PT[d.weekday()]}, {d.day:02d}/{d.month:02d}"
    a = write_agenda(read_sources(), periodo_ia, [h["titulo"] for h in hist])
    if not a:
        print("Poucos eventos confiáveis para a semana.")
        return
    # do jeito do carrossel (pedido do Rafael, 21/12): capa com as fotos, UM evento por story e o cartão final.
    # Antes era uma arte só com a lista; um por story dá foto grande, a pessoa toca pro próximo e fica mais tempo.
    ag = datetime.now(BRT)
    de = ag + timedelta(days=1) if amanha else ag
    ate = de if (hoje or amanha) else ag + timedelta(days=6 - ag.weekday())
    evs = revisor.equilibra(revisor.eventos_validos(a["eventos"], de.date(), ate.date()), 5 if (hoje or amanha) else 7)
    if len(evs) < 2:
        print("Depois da revisão sobraram poucos eventos para os stories.")
        return
    # não repete a sequência: o "amanhã" de ontem à noite e o "hoje" de hoje traziam os mesmos eventos (23/12)
    recentes = set()
    for h in hist:
        q = _quando(h.get("quando"))
        if q and datetime.now(BRT) - q < timedelta(hours=26) and h.get("modo") == "story":
            recentes |= {str(n).lower() for n in h.get("eventos", [])}
    novos = [e for e in evs if str(e.get("nome", "")).lower() not in recentes]
    if recentes and len(novos) < max(2, len(evs) // 2):
        print("Stories da agenda: quase tudo já saiu nos stories das últimas 26 h. Não repito.")
        return
    evs = novos or evs
    _fotos(evs, ia=3)
    titulo = "Hoje em Cascavel" if hoje else ("Amanhã em Cascavel" if amanha else "A semana em Cascavel")
    m = ["", "JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]
    if hoje or amanha:
        d = datetime.now(BRT) + timedelta(days=1 if amanha else 0)
        intervalo, mes = f"{d.day:02d}", m[d.month]
        sufixo = "pra hoje" if hoje else "pra amanhã"
    else:
        seg = datetime.now(BRT) - timedelta(days=datetime.now(BRT).weekday())
        intervalo, mes = _intervalo(seg, seg + timedelta(days=6))
        sufixo = "pra tua semana"
    stamp = _stamp()

    def monta(evs):
        pages = ([art.agenda_capa(titulo, intervalo, mes, evs, h=1920, gancho=f"*{len(evs)} rolês* {sufixo}")] +
                 [art.agenda_evento(e, i + 1, len(evs), h=1920) for i, e in enumerate(evs)] + [art.agenda_fim(h=1920)])
        return art.shoot(pages, ROOT / "media" / stamp[:6] / f"{stamp}-semana", "semana", h=1920)
    files, evs = _sem_paginas_ruins(monta(evs), evs, 1, monta, 2)
    if DRY:
        _preview(files, json.dumps(evs, ensure_ascii=False)[:2000])
        return
    hist.append({"titulo": periodo_ia, "quando": stamp, "eventos": [e["nome"] for e in evs], "modo": "story"})
    _save(AGENDAS, hist[-100:])
    _push(f"semana {stamp}")
    from instagram import IG
    ig = IG()
    for f in files:  # na ordem: capa, eventos, cartão final
        print("Story da agenda:", ig.post_story(_url(f)))
        time.sleep(8)


def _resposta_conferida(mid, texto, n=0, hoje=None, raiz=None):
    """(resposta pronta de config/respostas.yaml ou None, se a pergunta é sobre o evento estar de pé)."""
    import unicodedata
    import yaml
    t = unicodedata.normalize("NFKD", str(texto).lower()).encode("ascii", "ignore").decode()
    hoje = hoje or datetime.now(BRT).date().isoformat()
    try:
        prontas = yaml.safe_load(((raiz or ROOT) / "config" / "respostas.yaml").read_text(encoding="utf-8")) or []
    except Exception:
        prontas = []
    for r in prontas:
        if str(r.get("mid")) == str(mid) and str(r.get("ate", "")) >= hoje and re.search(r["se"], t):
            return r["textos"][n % len(r["textos"])], True
    return None, bool(re.search(r"cancelad|cancelou|cancelaram|adiad|adiou|(ainda )?vai (ter|rolar|acontecer)( o show| a festa)?( mesmo)?( hoje| amanha)?\s*\?|ta confirmado", t))


PERGUNTA_DONO = re.compile(r"mesmo dono|quem [ée] o dono|\bdono (?:da|dessa|desta) p[aá]gina|quem (?:cuida|administra|faz|t[aá] por tr[aá]s)|de quem [ée] (?:a|essa|esta) p[aá]gina|(?:é|e) (?:rob[oô]|ia)\s*\?", re.I)


QUENTE_ARQ = ROOT / "state" / "bombou.json"


def _bombando(m: dict, agora=None) -> bool:
    """Post de até 48 h com reação muito acima do nosso normal (mediana de 3 curtidas; o do Livinho teve 134)."""
    try:
        idade = ((agora or datetime.now(timezone.utc)) - datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")).total_seconds() / 3600
    except (KeyError, ValueError, TypeError):
        return False
    return 0 <= idade <= 48 and (int(m.get("like_count") or 0) >= 30 or int(m.get("comments_count") or 0) >= 12)


def _aproveita_bombou(ig, posts):
    """Post bombando: comenta o convite pra seguir (1 vez por post) e avisa o Rafael na hora, enquanto ainda tem gente chegando.
    31/12: o cancelamento do Livinho alcançou 7.321 pessoas, só 150 abriram o perfil, e ninguém foi convidado a ficar."""
    feitos = _load(QUENTE_ARQ, [])
    for m in posts:
        if m["id"] in feitos or not _bombando(m) or re.match(r"\W*publicidade", str(m.get("caption", "")), re.I):
            continue
        if DRY:
            print("Bombou (teste):", m["id"])
            continue
        feitos.append(m["id"])
        _save(QUENTE_ARQ, feitos[-200:])
        try:
            ig.comenta(m["id"], "📌 Aqui a gente avisa quando muda algo em Cascavel: show, água, trânsito, tempo. Segue o @guizocascavel pra saber antes 🐍")
            ok = "Já comentei o convite pra seguir. Fixa ele no topo (segura o dedo no comentário > fixar)."
        except Exception as e:
            print("Convite no post falhou:", str(e)[:150])
            ok = "Não consegui comentar o convite pra seguir."
        _avisa(f"🔥 Post bombando: {m.get('like_count', 0)} curtidas e {m.get('comments_count', 0)} comentários.\n{str(m.get('caption', ''))[:80]}\n{m.get('permalink', '')}\n\n{ok}")


def cmd_comments():
    from instagram import IG
    from writer import reply_comment
    ig = IG()
    done = set(_load(REPLIED, []))
    me = load_cfg()["perfil"]["usuario"]
    budget = 0 if _silencio() else 15  # de madrugada não responde (resposta às 3h tem cara de robô); as pautas seguem sendo lidas
    recentes = ig.recent_media(limit=6) if budget else []
    try:
        _aproveita_bombou(ig, recentes)
    except Exception as e:
        print("Post bombando:", str(e)[:150])
    for m in recentes:
        for c in ig.comments(m["id"]):
            if budget <= 0:
                break
            if c["id"] in done or c.get("username") == me:
                continue
            if any(r.get("username") == me for r in c.get("replies", {}).get("data", [])):
                done.add(c["id"])
                continue
            txt, duvida = _resposta_conferida(m["id"], c.get("text", ""), len(done))
            if duvida and not txt:  # "foi cancelado?": a IA só conhece a legenda e garantiria o evento
                print("Pergunta sobre evento de pé ou não: fica pro dono.")
                done.add(c["id"])
                if not DRY:
                    try:
                        import radar
                        radar.send(f"❓ Perguntaram num post se o evento está de pé:\n\"{c.get('text', '')[:200]}\"\n\nPost: {m.get('caption', '')[:80]}\n\nNão respondi, porque precisa conferir antes.")
                    except Exception as e:
                        print("Aviso da pergunta falhou:", str(e)[:120])
                continue
            if not txt and PERGUNTA_DONO.search(c.get("text", "")):  # quem é o dono, quem paga: resposta é do Rafael
                print("Pergunta sobre o dono da página: fica pro dono.")
                done.add(c["id"])
                if not DRY:
                    _avisa(f"👤 Perguntaram num post quem está por trás da página:\n\"{c.get('text', '')[:200]}\"\n\nPost: {m.get('caption', '')[:80]}\n\nNão respondi: essa é tua.")
                continue
            txt = txt or reply_comment(m.get("caption", ""), c.get("text", ""))
            done.add(c["id"])
            if txt and not DRY:
                ig.reply(c["id"], txt)
                budget -= 1
                time.sleep(20)
            print("Comentário:", "respondido" if txt else "sem resposta")  # registro é público: nada de @ nem texto de leitor
    _save(REPLIED, list(done)[-5000:])
    import radar
    if not _silencio():
        try:  # eventos dos perfis das casas: no máximo a cada 6 h, só post novo
            radar.eventos_dos_perfis()
        except Exception as e:
            print("Eventos dos perfis falharam:", str(e)[:200])
    if radar.ativo():
        for f in (radar.inbox, radar.ig_inbox) + (() if _silencio() else (radar.radar,)):
            try:
                print(f.__name__, "->", f())
            except Exception as e:
                print(f.__name__, "falhou:", e)
    _git(["state", "config/pautas.yaml", "config/reserva", "config/fila", "media/radar"], "comentários e telegram")


def _resumo_uso(dias=7) -> str:
    """Quanto de IA o robô usou na semana e em quê (tokens; o preço depende do modelo)."""
    tudo = _load(USO_IA, {})
    corte = (datetime.now(BRT) - timedelta(days=dias)).strftime("%Y-%m-%d")
    soma = {}
    for dia, tarefas in tudo.items():
        if dia < corte:
            continue
        for t, d in tarefas.items():
            a = soma.setdefault(t, {"chamadas": 0, "entrada": 0, "saida": 0})
            for k in a:
                a[k] += d.get(k, 0)
    if not soma:
        return ""
    ordem = sorted(soma.items(), key=lambda x: -(x[1]["entrada"] + 5 * x[1]["saida"]))  # saída custa ~5x a entrada
    tot_e, tot_s = sum(v["entrada"] for v in soma.values()), sum(v["saida"] for v in soma.values())
    ln = [f"🤖 Uso da IA em {dias} dias: {tot_e / 1e6:.2f} mi de tokens de entrada e {tot_s / 1e6:.2f} mi de saída."]
    ln += [f"• {t}: {v['chamadas']} chamadas, {v['entrada'] // 1000} mil entrada / {v['saida'] // 1000} mil saída" for t, v in ordem[:5]]
    return "\n".join(ln)


PRECO_IA = {"principal": (2.0, 10.0), "leve": (0.1, 0.5)}  # US$ por milhão de tokens (entrada, saída): Sonnet 5.6 e Haiku 5.5, dez/2026


def _custo_dia(d: dict) -> float:
    t = 0.0
    for nome, v in d.items():
        e, s = PRECO_IA["leve" if "(leve)" in nome else "principal"]
        t += (v.get("entrada", 0) * e + v.get("saida", 0) * s) / 1e6
        if nome.startswith("pesquisa"):
            t += v.get("chamadas", 0) * 0.02  # até 2 buscas por chamada, US$ 0,01 cada
        if nome.startswith("caçador"):
            t += v.get("chamadas", 0) * 0.03
    return t


def _aviso_saldo(uso: dict, ia: dict, hoje: str) -> str:
    """Conta quanto resta do crédito da Anthropic desde o último saldo anotado (ia.saldo_usd / ia.saldo_em) e avisa antes de acabar."""
    if not ia.get("saldo_usd") or not ia.get("saldo_em"):
        return ""
    dias = [d for d in sorted(uso) if str(ia["saldo_em"]) <= d <= hoje]
    resta = float(ia["saldo_usd"]) - sum(_custo_dia(uso[d]) for d in dias)
    media = sum(_custo_dia(uso[d]) for d in dias[-5:]) / max(1, len(dias[-5:]))
    faltam = resta / media if media > 0 else 99
    print(f"Crédito Anthropic (estimativa): US$ {resta:.2f}, uns {faltam:.0f} dias")
    if faltam > 3:
        return ""
    return (f"💳 O crédito da Anthropic deve acabar em {max(0, int(faltam))} dia(s): restam uns US$ {max(0, resta):.2f} e o robô gasta US$ {media:.2f} por dia. "
            "Recarrega em console.anthropic.com > Billing. Sem crédito, não sai post.")


def _reconfere_eventos(maximo=3):
    """Evento que já divulgamos e acontece nos próximos 3 dias: pesquisa se mudou, cancelou ou esgotou e avisa o Rafael.
    (O show do MC Livinho passou de 4/12 para 28/12 e o guizo não percebeu.)"""
    from writer import evento_mudou
    hoje = datetime.now(BRT).date()
    feitos = 0
    for h in reversed(_load(HISTORY, [])[-60:]):
        r = h.get("reel") or {}
        m = re.search(r"(\d{1,2})/(\d{1,2})", str(r.get("quando") or ""))
        if h.get("tipo") != "EVENTO" or not m:
            continue
        try:
            d = datetime(hoje.year, int(m.group(2)), int(m.group(1))).date()
        except ValueError:
            continue
        if d < hoje - timedelta(days=200):  # evento de janeiro divulgado em dezembro
            d = d.replace(year=hoje.year + 1)
        if not 0 <= (d - hoje).days <= 3:
            continue
        o_que = evento_mudou(h["titulo"], r["quando"], r.get("onde", ""))
        print("Reconferi:", plain_t(h["titulo"]), "->", o_que or "sem mudança")
        if o_que:
            _avisa(f"⚠️ Evento que já postamos pode ter mudado: \"{plain_t(h['titulo'])}\" ({r['quando']}).\n{o_que}\nVale conferir e corrigir o post.")
        feitos += 1
        if feitos >= maximo:
            break


def cmd_metricas():
    """1x por dia (07:10): lê o resultado dos posts recentes na API oficial, guarda em state/metricas.json e, na
    segunda, manda o relatório da semana no Telegram. O resumo vira aprendizado na escolha de pauta (writer)."""
    import metricas
    if not os.environ.get("IG_ACCESS_TOKEN"):
        print("Métricas: sem token do Instagram.")
        return
    n = metricas.coletar(_load(HISTORY, []), _load(AGENDAS, []))
    print("Métricas: posts acompanhados:", n)
    print(metricas.resumo_para_ia() or "Métricas: ainda poucos posts medidos para tirar conclusão.")
    if datetime.now(BRT).weekday() == 0 or os.environ.get("RELATORIO") == "1":
        if metricas.grava_desempenho(ROOT / "config" / "aprendizados.md", _load(ROOT / "state" / "qualidade.json", [])):
            print("Manual vivo: seção Desempenho atualizada.")
        rel = metricas.relatorio_semana(_load(ROOT / "state" / "qualidade.json", []))
        uso = _resumo_uso()
        rel = (rel + "\n\n" + uso) if rel and uso else rel
        print(rel)
        if rel:
            _avisa(rel)
    aviso = _aviso_saldo(_load(USO_IA, {}), load_cfg().get("ia", {}), datetime.now(BRT).strftime("%Y-%m-%d"))
    if aviso:
        _avisa(aviso)
    if not DRY:
        _validade_token()
        _confere_fila()
    try:
        _reconfere_eventos()
    except Exception as e:
        print("Reconferência de eventos falhou:", str(e)[:150])
    if not DRY:
        _git(["state", "config/aprendizados.md"], "métricas")


# ------------------------------------------------------------------ testes
def cmd_fontes():
    """Testa cada fonte e mostra o que veio (sem gastar IA e sem publicar)."""
    import contextlib
    import io
    log = io.StringIO()
    with contextlib.redirect_stdout(log):
        items = collect(max_age_h=72)
        if DRY:  # mede o plano B: a mesma busca no Bing, caso o Google recuse (31/12)
            import news
            for f in load_cfg()["fontes"]:
                if "news.google.com" in f["url"]:
                    try:
                        es = news._do_bing(f["url"]).entries
                        print(f"[plano B] {f['nome']}: {len(es)} no Bing", "|", "; ".join(e.get("title", "")[:60] for e in es[:2]))
                    except Exception as e:
                        print(f"[plano B] {f['nome']}: {str(e)[:80]}")
    rel = log.getvalue() + "\n" + "\n".join(f"- ({i['source']}) {i['title']}" for i in items[:80])
    print(rel)
    if DRY:
        _preview([], rel)  # relatório em media/preview/legenda.txt
        return
    from events import read_sources
    for s in read_sources():
        print(f"\n### {s['fonte']}: {len(s['texto'])} caracteres\n{s['texto'][:600]}")


def cmd_perfis():
    """Ficha dos perfis de config/pesquisar.txt (só leitura, dados públicos de conta comercial): bio, seguidores e últimos posts.
    Linha "perfil fotos" também guarda as artes recentes em media/parceiros, para analisar antes de desenhar (regra 3b-2)."""
    from instagram import IG
    from radar import _baixa_arte
    ig, out = IG(), _load(ROOT / "state" / "fichas.json", {})
    for l in (ROOT / "config" / "pesquisar.txt").read_text(encoding="utf-8").splitlines():
        p, *op = l.split()
        try:
            d = ig._get(ig.user, fields="business_discovery.username(%s){username,name,biography,website,followers_count,media_count,media.limit(18)"
                        "{caption,like_count,comments_count,timestamp,permalink,media_type,media_url}}" % p)["business_discovery"]
        except Exception as e:
            out[p] = {"erro": str(e)[:160]}
            print(p, "fora:", str(e)[:120])
            continue
        ms = d.get("media", {}).get("data", [])
        out[p] = {"nome": d.get("name"), "bio": d.get("biography"), "site": d.get("website"), "seg": d.get("followers_count"), "posts": d.get("media_count"),
                  "midia": [{"q": m["timestamp"][:10], "t": m["media_type"], "l": m.get("like_count"), "c": m.get("comments_count"), "leg": (m.get("caption") or "")[:700],
                             "link": m["permalink"]} for m in ms]}
        if "fotos" in op:
            n = 0
            for i, m in enumerate(ms):
                if m["media_type"] != "VIDEO" and m.get("media_url") and n < 7:
                    try:
                        _baixa_arte(m["media_url"], ROOT / "media" / "parceiros" / f"{p}-{i}.jpg")
                        n += 1
                    except Exception as e:
                        print("foto", p, str(e)[:80])
        time.sleep(1)
    _save(ROOT / "state" / "fichas.json", out)
    _git(["state/fichas.json", "media/parceiros"], "fichas de perfis")


def cmd_descobrir(varredura=True):
    """Procura canais novos de informação (sem IA e sem publicar)."""
    import descobre
    descobre.roda(varredura)
    _git(["state/fontes_descobertas.json", "state/perfis_descobertos.json"], "fontes descobertas")


def cmd_lancamento():
    """Publica o post e o story de lançamento (uma vez só)."""
    import art
    from lancamento import LEGENDA, launch
    stamp = _stamp()
    out = ROOT / "media" / stamp[:6] / f"{stamp}-lancamento"
    post = art.shoot([launch(1350)], out, "post")[0]
    story = art.shoot([launch(1920)], out, "story", h=1920)[0]
    if DRY:
        _preview([post, story], LEGENDA)
        return
    _push(f"lancamento {stamp}")
    from instagram import IG
    ig = IG()
    print("Post de lançamento:", ig.post_image(_url(post), LEGENDA))
    time.sleep(30)
    print("Story de lançamento:", ig.post_story(_url(story)))


def cmd_fblancamento():
    """Publica na Página do Facebook a arte de lançamento já usada no Instagram (uma vez só)."""
    import facebook
    from lancamento import LEGENDA_FB
    feito = ROOT / "state" / "fb_lancamento.txt"
    if feito.exists():
        print("Lançamento já publicado no Facebook:", feito.read_text())
        return
    arte = sorted(ROOT.glob("media/*/*-lancamento/post_01.jpg"))[-1]
    page = str(load_cfg().get("facebook_page_id", ""))
    if DRY:
        print("Publicaria no Facebook:", _url(arte), "\n", LEGENDA_FB)
        return
    pid = facebook.publicar(page, [_url(arte)], LEGENDA_FB)
    print("Facebook lançamento:", pid)
    feito.parent.mkdir(exist_ok=True)
    feito.write_text(pid)
    _git(["state"], "facebook: lançamento publicado")


def cmd_fbteste():
    """Só confere se o robô consegue falar com a Página do Facebook (não publica nada)."""
    import facebook
    page = str(load_cfg().get("facebook_page_id", ""))
    try:
        facebook._page_token(page)
        print("Facebook OK: o robô tem acesso à Página", page)
    except Exception as e:
        print("Facebook SEM acesso:", e)


def cmd_audioteste():
    """Confere se o robô tem acesso à biblioteca de músicas do Instagram (não publica nada)."""
    try:
        from ig_audio import teste
        teste()
        print("Música do Instagram: OK")
    except Exception as e:
        print("Música do Instagram SEM acesso:", str(e)[:400])


def cmd_demo():
    import art
    d = {"tipo": "NOVIDADE", "selo": "NOVIDADE NA CIDADE", "titulo": "Abriu o primeiro *bar no terraço* do Centro",
         "subtitulo": "Vista para a Avenida Brasil e música ao vivo de quarta a domingo.", "onde": "Rua Paraná, 2000",
         "quando": "qua a dom, 18h", "slide2_texto": "O espaço fica no 12º andar e tem capacidade para 200 pessoas.",
         "fonte_principal": "Exemplo", "dados": [{"rotulo": "LIMITE", "valor": "50 km/h"}, {"rotulo": "VALE DESDE", "valor": "hoje"}]}
    alert = dict(d, tipo="ALERTA", selo="RADAR NOVO", titulo="Radar *novo* na Av. Brasil", onde="Av. Brasil x R. Pres. Bernardes")
    pages = [art.cover_text(d, swipe=True), art.cover_alert(alert), art.detail(d), art.cta()]
    print(art.shoot(pages, ROOT / "media" / "demo", "demo"))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "demo"
    ig = [] if DRY else ["IG_ACCESS_TOKEN", "IG_USER_ID"]
    needs = {"post": ["ANTHROPIC_API_KEY"] + ig, "agenda": ["ANTHROPIC_API_KEY"] + ig, "reel": ig, "story": ig,
             "clima": ["ANTHROPIC_API_KEY"] + ig, "semana": ["ANTHROPIC_API_KEY"] + ig, "hoje": ["ANTHROPIC_API_KEY"] + ig, "plantao": ["ANTHROPIC_API_KEY"] + ig, "destaque": ["ANTHROPIC_API_KEY"] + ig, "pronto": ig, "reel_pronto": ig, "reel_agenda": ["ANTHROPIC_API_KEY"] + ig, "reel_semana": ["ANTHROPIC_API_KEY"] + ig, "lancamento": ig, "comments": ["ANTHROPIC_API_KEY", "IG_ACCESS_TOKEN", "IG_USER_ID"]}
    if not DRY and cmd not in ("fontes", "demo", "lancamento", "fbteste", "fblancamento", "audioteste") and not load_cfg().get("ativo", False):
        print("Robô pausado (ativo: false em config/settings.yaml). Nada foi publicado.")
        sys.exit(0)
    if (not DRY and AUTOMATICO and _silencio()
            and cmd in ("post", "agenda", "destaque", "reel", "story", "hoje", "semana", "lista", "combustivel", "alerta")):
        print("Horário de silêncio (0h às 7h): nada é publicado. O GitHub atrasou esta rodada; fica para o próximo horário.")
        sys.exit(0)
    if not DRY and cmd in ("post", "agenda", "destaque", "lista", "combustivel", "chuva", "alerta") and _feed_fechado():
        print("Feed fechado hoje (o Rafael marcou o último post do dia). Nada sai no feed até amanhã.")
        sys.exit(0)
    missing = [k for k in needs.get(cmd, []) if not os.environ.get(k)]
    if missing:
        print(f"Aguardando configuração: faltam os secrets {missing}. Nada foi feito.")
        sys.exit(0)
    comandos = {"post": cmd_post, "agenda": cmd_agenda, "destaque": cmd_destaque, "pronto": cmd_pronto, "reel_agenda": cmd_reel_agenda, "lista": cmd_lista, "reel_pronto": cmd_reel_pronto, "reel_semana": lambda: cmd_reel_agenda(semana=True), "semana": cmd_semana, "hoje": cmd_hoje, "plantao": cmd_plantao, "reel": cmd_reel, "story": cmd_story, "clima": cmd_clima,
     "comments": cmd_comments, "lancamento": cmd_lancamento, "fbteste": cmd_fbteste, "audioteste": cmd_audioteste, "combustivel": cmd_combustivel, "fblancamento": cmd_fblancamento, "fontes": cmd_fontes, "metricas": cmd_metricas, "chuva": lambda: cmd_chuva(forcar=True), "alerta": lambda: cmd_alerta(forcar=DRY), "demo": cmd_demo, "teste_telegram": cmd_teste_telegram, "imagens": cmd_imagens, "musicas": cmd_musicas, "descobrir": cmd_descobrir, "perfis": cmd_perfis, "testar_fontes": lambda: cmd_descobrir(False)}
    # diário da grade: o fiscal (src/fiscal.py) lê isto para saber o que ficou para trás
    if not DRY and cmd in PUBLICAM and not _silencio() and not _acesso_ok():
        if cmd == "plantao":  # registra a olhada, para o fiscal testar de novo só daqui a 40 min
            st = _load(PLANTAO, {"vistos": [], "dia": "", "hoje": 0})
            st.setdefault("ultima", (datetime.now(BRT) - timedelta(hours=8)).isoformat(timespec="seconds"))
            st["tentou"] = datetime.now(BRT).isoformat(timespec="seconds")
            _save(PLANTAO, st)
            _git(["state/plantao.json"], "plantão: sem acesso")
        print("Sem acesso ao Instagram (token). Nada foi tentado; o que está marcado sai assim que o acesso voltar.")
        sys.exit(0)
    slot = "" if DRY else (os.environ.get("GUIZO_SLOT") or fiscal.slot_agora(cmd, os.environ.get("GUIZO_CRON", "")))
    slot = _slot_do_diario(slot)
    if slot and AUTOMATICO and not slot.startswith("fila:"):
        if fiscal.diario(ROOT).get(slot, {}).get("situacao") == "feito":
            print(f"'{slot}' já saiu hoje: esta rodada chegou atrasada e não repete.")
            sys.exit(0)
        if fiscal.vencido(slot):
            print(f"Passou da hora de '{slot}': esta rodada chegou tarde demais.")
            sys.exit(0)

    def _diario(situacao, motivo=""):
        if slot:
            try:
                fiscal.anota(slot, situacao, ROOT, motivo=motivo)
                _git(["state/grade.json"], f"grade: {slot} {situacao}")
            except Exception as e:
                print("Diário da grade falhou:", str(e)[:150])

    _diario("inicio")
    try:
        antes = _saidas()
        comandos[cmd]()
        if DRY and MOTIVO:  # teste que não gerou post: deixa o motivo onde dá para ler
            _preview([], "NADA SERIA PUBLICADO: " + "; ".join(dict.fromkeys(MOTIVO)))
        if slot in ("post_manha", "post_tarde", "destaque", "agenda", "reel") and MOTIVO and _saidas() == antes:
            _diario("vazio", "; ".join(dict.fromkeys(MOTIVO)))
            if fiscal.diario(ROOT).get(slot, {}).get("tentativas", 0) >= fiscal.MAX_TENTATIVAS:
                _avisa(f"📭 O horário \"{slot}\" ficou sem post hoje: " + "; ".join(dict.fromkeys(MOTIVO))
                       + ".\nTem algo pra eu postar? Manda aqui, ou deixa um post na reserva.")
        else:
            _diario("feito")
    except BaseException as e:  # nenhuma rodada morre calada: o Rafael fica sabendo no Telegram (1 aviso por dia por tipo de erro)
        if isinstance(e, (SystemExit, KeyboardInterrupt)):
            raise
        _diario("falhou")
        _alerta_falha(cmd, e)
        if cmd in ("post", "destaque") and re.search(r"credit balance is too low|authentication_error|invalid x-api-key", str(e)) and not DRY:
            _reserva_sem_ia()
        raise
    finally:
        _fecha_uso()
