"""Telegram do guizo: recebe as pautas que o dono manda e envia comentários prontos para posts em alta.

- Pautas: o Rafael compartilha um link, print ou texto com o @guizoo_bot. De hora em hora o robô lê,
  a IA decide se vale post e, se valer, entra na fila (config/pautas.yaml) do próximo post do feed.
- Radar: de hora em hora o robô olha os posts recentes (menos de 6 h) de perfis grandes de Cascavel,
  separa os que estão bombando e manda no Telegram o link + um comentário pronto para colar.
"""
import html
import json
import os
import re
import statistics
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "telegram.json"
RADAR = ROOT / "state" / "radar.json"
PAUTAS = ROOT / "config" / "pautas.yaml"
BRT = timezone(timedelta(hours=-3))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}


def _load(p, d):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return d


def _save(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def ativo() -> bool:
    return bool(os.environ.get("TELEGRAM_TOKEN", "").strip())


def tg(method, **data):
    tok = os.environ["TELEGRAM_TOKEN"].strip()
    r = requests.post(f"https://api.telegram.org/bot{tok}/{method}", data=data, timeout=30)
    j = r.json()
    if not j.get("ok"):
        print("[telegram]", method, j)
    return j.get("result")


def send(text, preview=False):
    st = _load(STATE, {})
    if not st.get("chat_id"):
        print("[telegram] ainda sem chat: mande /start para o bot")
        return
    tg("sendMessage", chat_id=st["chat_id"], text=text[:4000], disable_web_page_preview="false" if preview else "true")


def tem_chat() -> bool:
    return ativo() and bool(_load(STATE, {}).get("chat_id"))


def enviar_reel(video, capa, legenda, titulo="") -> bool:
    """Reel pronto para o Rafael postar na mão (com a música do Instagram): vídeo, capa e legenda para copiar."""
    st = _load(STATE, {})
    if not ativo() or not st.get("chat_id"):
        return False
    tok = os.environ["TELEGRAM_TOKEN"].strip()
    url = f"https://api.telegram.org/bot{tok}/"
    chat = st["chat_id"]
    try:
        requests.post(url + "sendMessage", data={"chat_id": chat, "text": f"🎬 Reel pronto pra postar: {titulo}\n\n"
                      "1) Salva o vídeo e a capa\n2) No Instagram: Reel > vídeo > coloca a música que quiser\n"
                      "3) Capa: escolhe a imagem da capa no rolo\n4) Cola a legenda (próxima mensagem)\n"
                      "Se a capa tiver IA, liga o rótulo 'Feito com IA'."}, timeout=30)
        with open(video, "rb") as f:
            r = requests.post(url + "sendVideo", data={"chat_id": chat, "supports_streaming": "true"},
                              files={"video": (Path(video).name, f, "video/mp4")}, timeout=300).json()
        if not r.get("ok"):
            print("[telegram] vídeo falhou:", r)
            return False
        if capa and Path(capa).exists():
            with open(capa, "rb") as f:  # como documento: vai sem compressão, em qualidade cheia
                requests.post(url + "sendDocument", data={"chat_id": chat, "caption": "Capa do reel"},
                              files={"document": (Path(capa).name, f, "image/jpeg")}, timeout=120)
        requests.post(url + "sendMessage", data={"chat_id": chat, "text": legenda[:4000]}, timeout=30)
        return True
    except Exception as e:
        print("[telegram] envio do reel falhou:", e)
        return False


# ------------------------------------------------------------------ pautas
def _page_info(url: str) -> dict:
    """Título, descrição e texto de um link (matéria, post ou reel público)."""
    out = {"link": url, "titulo": "", "texto": ""}
    try:
        r = requests.get(url, headers=UA, timeout=20)
        page = r.text
        def meta(p):
            m = re.search(rf'<meta[^>]+(?:property|name)=["\']{p}["\'][^>]+content=["\']([^"\']+)', page, re.I) or \
                re.search(rf'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']{p}["\']', page, re.I)
            return html.unescape(m.group(1)) if m else ""
        out["titulo"] = meta("og:title") or (re.search(r"<title>(.*?)</title>", page, re.S | re.I) or [None, ""])[1]
        desc = meta("og:description") or meta("description")
        from news import article_text
        corpo = article_text(url) if "instagram.com" not in url and "tiktok.com" not in url else ""
        out["texto"] = (desc + "\n" + corpo)[:3500]
        out["img"] = meta("og:image")
    except Exception as e:
        print("[pauta] não abriu", url, e)
    return out


RESERVA = ROOT / "config" / "reserva"


def _achata(t: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", str(t).lower()).encode("ascii", "ignore").decode().strip()


def _lista_reserva() -> list:
    """[(nome, dados)] dos posts guardados que ainda valem."""
    hoje = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%d")
    out = []
    for f in sorted(RESERVA.glob("*.json")):
        d = _load(f, None)
        if isinstance(d, dict) and str(d.get("valido_ate", "")) >= hoje:
            out.append((f.stem, d))
    return out


def comando_reserva(texto: str) -> bool:
    """Aprovação pelo Telegram: "reserva", "ver agua", "libera agua", "segura agua", "posta agua", "libera tudo".
    Devolve True se a mensagem era um comando (não vira pauta)."""
    p = _achata(texto).split()
    if not p or p[0].strip("/") not in ("reserva", "ver", "libera", "liberar", "segura", "segurar", "posta", "postar") or len(p) > 3:
        return False
    cmd, alvo = p[0].strip("/"), " ".join(p[1:])
    lista = _lista_reserva()
    if cmd == "reserva":
        send("📦 Posts guardados:\n" + ("\n".join(f"{'⏳' if d.get('rascunho') else '✅'} {n}: {d.get('titulo', '')} (até {d['valido_ate'][8:]}/{d['valido_ate'][5:7]})"
                                                for n, d in lista) or "nenhum") + "\n\nver NOME · libera NOME · segura NOME · posta NOME · libera tudo")
        return True
    if not alvo:
        return False
    achados = lista if alvo == "tudo" and cmd.startswith("libera") else [(n, d) for n, d in lista if alvo in _achata(n) or alvo in _achata(d.get("titulo", ""))]
    if not achados:
        if cmd in ("ver", "posta", "postar"):  # "posta sobre..." pode ser pauta de verdade
            return False
        send(f"Não achei \"{alvo}\" na reserva. Manda \"reserva\" pra ver os nomes.")
        return True
    if len(achados) > 1 and alvo != "tudo":
        send("Qual deles? " + ", ".join(n for n, _ in achados))
        return True
    for n, d in achados:
        f = RESERVA / f"{n}.json"
        if cmd == "ver":
            tg("sendMediaGroup", chat_id=_load(STATE, {}).get("chat_id"), media=json.dumps([{"type": "photo", "media": u} for u in d.get("slides", [])[:10]]))
            send(d.get("legenda", ""))
            continue
        d["rascunho"] = cmd.startswith("segura")
        if cmd.startswith("posta"):
            fila = ROOT / "config" / "fila"
            fila.mkdir(parents=True, exist_ok=True)
            d["publicar_em"] = datetime.now(timezone(timedelta(hours=-3))).strftime("%Y-%m-%dT%H:%M")
            (fila / f"{n}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            f.unlink()
        else:
            f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    nomes = ", ".join(n for n, _ in achados)
    if cmd.startswith("posta"):
        send(f"🚀 {nomes} vai pro ar na próxima passada do robô (entre 7h e 23h).")
    elif cmd.startswith("libera"):
        send(f"✅ Liberado: {nomes}. Sai quando faltar notícia boa, dentro do prazo de cada um.")
    elif cmd.startswith("segura"):
        send(f"⏳ Segurado: {nomes}. Só sai se você liberar.")
    return True


def avisa_reserva():
    """Rascunho novo na reserva: um aviso só, com todos, de manhã em diante."""
    if datetime.now(timezone(timedelta(hours=-3))).hour < 8 or not tem_chat():
        return
    st = _load(STATE, {})
    ja = set(st.get("reserva_avisada", []))
    novos = [(n, d) for n, d in _lista_reserva() if d.get("rascunho") and n not in ja]
    if not novos:
        return
    send(f"📦 {len(novos)} post(s) pronto(s) esperando teu ok:\n" + "\n".join(f"• {n}: {d.get('titulo', '')}" for n, d in novos)
         + "\n\nResponde aqui:\nver NOME (mostra o post)\nlibera NOME (sai em dia fraco)\nposta NOME (sai agora)\nlibera tudo")
    st = _load(STATE, {})
    st["reserva_avisada"] = sorted(ja | {n for n, _ in novos})[-100:]
    _save(STATE, st)


def inbox():
    """Lê o que chegou no bot e transforma em pauta (ou descarta com o motivo)."""
    from writer import avaliar_pauta
    st = _load(STATE, {})
    ups = tg("getUpdates", offset=st.get("offset", 0), timeout=0) or []
    novas = 0
    for u in ups:
        st["offset"] = u["update_id"] + 1
        m = u.get("message") or u.get("channel_post")
        if not m:
            continue
        chat = m["chat"]["id"]
        if not st.get("chat_id"):
            st["chat_id"] = chat  # o primeiro a mandar /start vira o dono
            _save(STATE, st)
            send("Pronto! O guizo vai te mandar aqui os comentários prontos e você pode me mandar pautas (link, print ou texto).")
        if chat != st["chat_id"]:
            continue
        texto = (m.get("text") or m.get("caption") or "").strip()
        if texto.startswith("/start"):
            continue
        if comando_reserva(texto):
            continue
        if _processa(texto, f"tg{u['update_id']}", "Telegram"):
            novas += 1
    _save(STATE, st)
    try:
        avisa_reserva()
    except Exception as e:
        print("Aviso da reserva falhou:", str(e)[:120])
    return novas


def _processa(texto: str, pid: str, canal: str) -> bool:
    """Lê o material (texto + links), a IA decide se vale e, se valer, põe na fila do próximo post."""
    from writer import avaliar_pauta
    links = re.findall(r"https?://\S+", texto)
    material = texto
    for l in links[:2]:
        info = _page_info(l)
        material += f"\n\n[link {l}]\n{info['titulo']}\n{info['texto']}"
    if not material.strip():
        send(f"Recebi pelo {canal}, mas não consegui ler nada. Manda o link ou um texto junto 🙏")
        return False
    r = avaliar_pauta(material)
    if not r.get("vale"):
        send(f"[{canal}] Essa eu deixei passar: {r.get('motivo', 'não rendeu post')}.")
        return False
    fila = (yaml.safe_load(PAUTAS.read_text(encoding="utf-8")) if PAUTAS.exists() else []) or []
    fila.append({"id": pid, "titulo": r["titulo"], "resumo": r["resumo"], "link": links[0] if links else "",
                 "fonte": r.get("fonte") or "leitor do guizo"})
    PAUTAS.write_text(yaml.safe_dump(fila[-30:], allow_unicode=True, sort_keys=False), encoding="utf-8")
    send(f"[{canal}] Boa! Entrou na fila: \"{r['titulo']}\". Sai no próximo post do feed (11h40 ou 17h20).")
    return True


CLIENTE = re.compile(r"anunci|divulga[rçc]|divulgue|parceria|patroc|publi(cidade|post|\b)|quanto (custa|cobra|é|fica|sai)|valor(es)?\b|pre[çc]o|tabela|or[çc]amento|contratar|m[ií]dia ?kit", re.I)
NAO_CLIENTE = re.compile(r"ingresso|entrada|show|festa|evento de voc|ganh(e|ar) (dinheiro|seguidor)|seguidores (reais|baratos)|curso|renda extra|investimento", re.I)


def quer_anunciar(texto: str) -> bool:
    """Mensagem de possível cliente ("quanto custa pra divulgar minha loja?"). Pergunta de preço de ingresso e spam ficam de fora."""
    t = str(texto or "")
    forte = re.search(r"anunci|divulga[rçc] (a |o |meu|minha|nossa|nosso|aqui|com voc)|quanto (custa|cobra).{0,30}(divulg|post|story|an[uú]nci)|parceria|patroc|m[ií]dia ?kit", t, re.I)
    return bool(forte and not re.search(r"seguidores (reais|baratos)|renda extra|investimento", t, re.I)) or bool(CLIENTE.search(t) and not NAO_CLIENTE.search(t) and len(t) <= 160)


def _avisa_cliente(quem: str, texto: str):
    """Cliente no direct é dinheiro: aviso na hora, com a resposta pronta. (Até 27/12 o robô ignorava pedido de anúncio.)"""
    send(f"💰 Tem gente querendo anunciar no guizo! @{quem} escreveu no direct:\n\"{texto[:300]}\"\n\nResponde rápido. Texto pronto pra colar 👇")
    send("Oi! Que bom que chamou 🙌 A divulgação no guizo é a partir de R$ 9,90, com a arte feita por nós.\n\n"
         "Me conta: o que você quer divulgar, até que dia vale e o @ da tua página? Se tiver foto boa, já manda junto.")


def _clientes_sem_resposta(conv: list, dono: str, eu: str, dias=45) -> list:
    """[(quem, dd/mm, texto)] das conversas em que alguém pediu anúncio e a última palavra não foi nossa."""
    corte, out = datetime.now(timezone.utc) - timedelta(days=dias), []
    for c in conv:
        ms = (c.get("messages") or {}).get("data", [])
        nome = lambda m: ((m.get("from") or {}).get("username") or "").lower()
        ms = sorted(ms, key=lambda m: str(m.get("created_time", "")))
        if not ms or nome(ms[-1]) in ("", eu, dono):
            continue
        for m in reversed(ms):
            if nome(m) in ("", eu, dono) or not quer_anunciar(m.get("message")):
                continue
            q = datetime.strptime(m["created_time"], "%Y-%m-%dT%H:%M:%S%z")
            if q >= corte:
                out.append((nome(m), q.astimezone(BRT).strftime("%d/%m"), m["message"].strip()))
            break
    return out


def _pedidos(conv: list, dono: str, st: dict, eu: str):
    """Quadro "Pediram no direct": mensagem de leitor que dá post vira aviso no Telegram do Rafael, que decide.
    O repositório e o registro das rodadas são PÚBLICOS: aqui só se guarda o código da mensagem, nunca o texto nem o @."""
    import hashlib
    vistos = set(st.get("pedidos_vistos", []))
    primeira = "pedidos_vistos" not in st
    corte = datetime.now(timezone.utc) - timedelta(hours=48)
    msgs, clientes = [], []
    for c in conv:
        for m in (c.get("messages") or {}).get("data", []):
            quem = ((m.get("from") or {}).get("username") or "").lower()
            cod = hashlib.sha256(str(m.get("id")).encode()).hexdigest()[:16]
            if not quem or quem in (dono, eu) or cod in vistos:
                continue
            vistos.add(cod)
            try:
                nova = datetime.strptime(m["created_time"], "%Y-%m-%dT%H:%M:%S%z") >= corte
            except Exception:
                nova = False
            if nova and not primeira and quer_anunciar(m.get("message")):
                clientes.append((quem, m["message"].strip()))
                continue
            if nova and len((m.get("message") or "").strip()) >= 12:
                msgs.append((quem, m["message"].strip()))
    st["pedidos_vistos"] = sorted(vistos)[-800:]
    for quem, texto in list({q: (q, t) for q, t in clientes}.values())[:5]:
        _avisa_cliente(quem, texto)
    if not st.get("clientes_revistos") and datetime.now(BRT).hour >= 8:  # uma vez só: quem pediu anúncio antes de 28/12 e ficou sem resposta
        st["clientes_revistos"] = True
        velhos = _clientes_sem_resposta(conv, dono, eu)
        if velhos:
            send(f"💰 Achei {len(velhos)} pedido(s) de anúncio antigos no direct do guizo que ficaram sem resposta:\n\n"
                 + "\n".join(f"• @{q} ({d}): \"{t[:120]}\"" for q, d, t in velhos[:10]) + "\n\nVale chamar cada um hoje.")
    if primeira or not msgs:  # na 1ª vez só memoriza: conversa antiga não vira aviso
        return
    from writer import pedidos_no_direct
    for p in pedidos_no_direct([t for _, t in msgs[:20]])[:3]:
        quem, texto = msgs[p["i"]]
        send(f"💬 Pediram no direct (@{quem}): \"{texto[:200]}\"\n\nDá post: {p.get('titulo') or p['tema']}\nPesquisar: {p['tema']}\n\n"
             "Se quiser fazer, manda essa mensagem pro Claude.")
    print(f"[direct] {len(msgs)} mensagem(ns) nova(s) de leitores analisada(s)")


def ig_inbox():
    """Lê o direct do guizo com o dono (perfil em `dono_instagram`): reels, posts e links que ele mandar viram pauta."""
    from instagram import IG
    cfg = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    dono = (cfg.get("dono_instagram") or "").lower()
    if not dono:
        return 0
    ig = IG()
    st = _load(STATE, {})
    vistos = set(st.get("ig_vistos", []))
    try:
        conv = ig._get(f"{ig.user}/conversations", platform="instagram",
                       fields="participants,messages.limit(15){id,message,from,created_time,attachments,shares}")["data"]
    except Exception as e:
        print("[direct] sem acesso às mensagens:", str(e)[:200])
        return 0
    novas = 0
    try:
        _pedidos(conv, dono, st, (cfg.get("perfil") or {}).get("usuario", "guizocascavel").lower())
    except Exception as e:
        print("[direct] pedidos dos leitores falharam:", type(e).__name__)
    for c in conv:
        nomes = [p.get("username", "").lower() for p in c.get("participants", {}).get("data", [])]
        if dono not in nomes:
            continue
        for m in reversed(c.get("messages", {}).get("data", [])):
            if m["id"] in vistos or (m.get("from", {}).get("username", "").lower() != dono):
                continue
            vistos.add(m["id"])
            partes = [m.get("message") or ""]
            for a in (m.get("attachments", {}) or {}).get("data", []):
                for k in ("video_data", "image_data", "generic_template", "share"):
                    v = a.get(k) or {}
                    partes += [str(v.get(x, "")) for x in ("url", "link", "title", "subtitle") if v.get(x)]
            for sh in (m.get("shares", {}) or {}).get("data", []):
                partes += [sh.get("link", ""), sh.get("description", ""), sh.get("name", "")]
            texto = " ".join(x for x in partes if x).strip()
            if texto and _processa(texto, f"ig{m['id'][-12:]}", "direct"):
                novas += 1
    st["ig_vistos"] = list(vistos)[-500:]
    _save(STATE, st)
    return novas


# ------------------------------------------------------------------ radar
def _discovery(username):
    from instagram import IG
    ig = IG()
    f = ("business_discovery.username(%s){username,followers_count,media.limit(10)"
         "{caption,like_count,comments_count,timestamp,permalink,media_type,media_url,thumbnail_url}}" % username)
    return ig._get(ig.user, fields=f)["business_discovery"]


def concorrencia(horas=36):
    """O que as páginas grandes de notícia de Cascavel já postaram (para não requentar o que todo mundo já viu)."""
    cfg = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    perfis = cfg.get("concorrentes", ["noticiascascavel", "cascavelemfatos", "cascavel.spotted", "rolezandocascavel", "cascavel_prefa"])
    agora = datetime.now(timezone.utc)
    out = []
    for p in perfis:
        try:
            d = _discovery(p)
        except Exception as e:
            print("[concorrência] pulei", p, str(e)[:100])
            if _sem_permissao(e):  # sem permissão: não adianta tentar os outros
                break
            continue
        for m in d.get("media", {}).get("data", []):
            ts = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
            h = (agora - ts).total_seconds() / 3600
            if h <= horas and m.get("caption"):
                out.append(f"(@{p}, há {int(h)}h) " + " ".join(m["caption"].split())[:160])
    return out


def _sem_permissao(e) -> bool:
    """Erro de permissão da Meta (não é falha passageira): insistir só deixa rastro de app tentando o que não pode."""
    t = str(e).lower()
    if "2207013" in t or "invalid user id" in t:  # perfil que não existe, mudou de @ ou não é comercial: não é falta de permissão
        return False
    return any(x in t for x in ('"code":10,', '"code": 10,', '"code":200,', '"code": 200,', "permission", "(#10)", "(#200)", '"code":190', '"code": 190'))


def radar(max_envios=4):
    """Radar de posts em alta. DISJUNTOR: no 1º erro de permissão a rodada para e o radar fica desligado por 7 dias
    (antes eram 22 chamadas recusadas por hora, o dia inteiro, e a Meta restringiu a conta por 'automação')."""
    from writer import comentario_para
    hora = datetime.now(BRT).hour
    if hora < 7 or hora > 23:
        return 0
    cfg = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    if not cfg.get("radar_ativo", True):
        return 0
    perfis = cfg.get("radar_perfis", [])
    st = _load(RADAR, {"enviados": [], "dia": "", "hoje": 0})
    st.setdefault("enviados", [])
    hoje = datetime.now(BRT).strftime("%Y-%m-%d")
    if str(st.get("pausado_ate", "")) > hoje:
        print("[radar] desligado até", st["pausado_ate"], "(a Meta recusou a leitura de outros perfis).")
        return 0
    if st.get("dia") != hoje:
        st.update(dia=hoje, hoje=0)
    limite = cfg.get("radar_limite_dia", 25)
    agora = datetime.now(timezone.utc)
    cand = []
    invalidos = set(st.get("invalidos", []))
    for p in perfis:
        if p in invalidos:
            continue
        try:
            d = _discovery(p)
        except Exception as e:
            if "2207013" in str(e) or "invalid user id" in str(e).lower():
                # perfil pessoal, privado, inexistente ou que trocou de @: a Meta só deixa ler perfil comercial/criador.
                # Anota e não tenta mais (pra tentar de novo, é só tirar o nome de "invalidos" em state/radar.json).
                invalidos.add(p)
                st["invalidos"] = sorted(invalidos)
                print("[radar] perfil fora do alcance da API (não é comercial ou não existe):", p)
                continue
            if _sem_permissao(e):
                st["pausado_ate"] = (datetime.now(BRT) + timedelta(days=7)).strftime("%Y-%m-%d")
                _save(RADAR, st)
                print("[radar] sem permissão para ler outros perfis:", str(e)[:160])
                if not st.get("avisado"):
                    st["avisado"] = True
                    _save(RADAR, st)
                    send("O radar de posts em alta foi desligado sozinho: a Meta recusa a leitura de outros perfis com o acesso atual. "
                         "Ele tenta de novo em 7 dias; o resto do guizo segue normal.")
                return 0
            print("[radar] pulei", p, str(e)[:120])
            continue
        media = d.get("media", {}).get("data", [])
        engs = [(x.get("like_count") or 0) + 3 * (x.get("comments_count") or 0) for x in media]
        med = statistics.median(engs) if engs else 0
        for x, e in zip(media, engs):
            ts = datetime.strptime(x["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
            horas = (agora - ts).total_seconds() / 3600
            if horas > 6 or x["permalink"] in st["enviados"]:
                continue
            ritmo = e / max(horas, 0.5)            # engajamento por hora
            base = max(med, 20) / 6
            if ritmo >= base * 1.3 or e >= med * 1.2:
                cand.append((ritmo, p, horas, x))
    cand.sort(key=lambda c: c[0], reverse=True)
    n = 0
    for ritmo, p, horas, x in cand:
        if n >= max_envios or st["hoje"] >= limite:
            break
        img = x.get("media_url") if x.get("media_type") != "VIDEO" else x.get("thumbnail_url")
        com = comentario_para(p, x.get("caption", ""), img)
        st["enviados"].append(x["permalink"])
        if not com:
            continue
        send(f"🔥 @{p} · há {horas:.0f}h · ❤️ {x.get('like_count', 0)} 💬 {x.get('comments_count', 0)}\n{x['permalink']}",
             preview=True)
        send(com)  # mensagem separada: segura e copia
        st["hoje"] += 1
        n += 1
    st["enviados"] = st["enviados"][-800:]
    _save(RADAR, st)
    return n


# ------------------------------------------------------------------ eventos dos perfis das casas
EVENTOS_AUTO = ROOT / "state" / "eventos_auto.json"
FOTOS_RADAR = ROOT / "media" / "radar"


def _baixa_arte(url, destino):
    """Salva a arte do post no repositório (o link do Instagram expira em poucos dias). 1080 px, JPEG leve."""
    import base64
    import io
    from PIL import Image
    r = requests.get(url, timeout=30, headers=UA)
    r.raise_for_status()
    im = Image.open(io.BytesIO(r.content)).convert("RGB")
    im.thumbnail((1080, 1350))
    destino.parent.mkdir(parents=True, exist_ok=True)
    im.save(destino, "JPEG", quality=86)
    mini = im.copy()
    mini.thumbnail((900, 900))
    b = io.BytesIO()
    mini.save(b, "JPEG", quality=80)
    return base64.b64encode(b.getvalue()).decode()


def _limpa_artes(todos, vivos):
    """Apaga a arte de evento vencido, menos a que outro evento ainda usa (um post da casa costuma anunciar 3 ou 4 dias;
    em 29/12 o primeiro venceu e levou embora o cartaz dos outros dois). Evento vivo sem arquivo fica sem "img"."""
    em_uso = {e.get("img") for e in vivos}
    for e in todos:
        if e.get("img") and e["img"] not in em_uso:
            (ROOT / e["img"]).unlink(missing_ok=True)
    for e in vivos:
        if e.get("img") and not str(e["img"]).startswith("http") and not (ROOT / e["img"]).exists():
            e.pop("img")


def eventos_dos_perfis(intervalo_h=6, dias=4, por_perfil=6) -> int:
    """Lê os posts recentes das casas e organizadores (config `eventos_perfis`), a IA tira os eventos com data e a arte
    vai junto. Resultado em state/eventos_auto.json, que entra na agenda, no destaque e nos stories como fonte confiável.
    Roda no máximo a cada `intervalo_h` horas e só lê post novo (cada post passa pela IA uma vez só)."""
    from writer import eventos_do_post
    cfg = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    perfis = cfg.get("eventos_perfis") or []
    st = _load(EVENTOS_AUTO, {"eventos": [], "vistos": [], "ultima": ""})
    agora = datetime.now(BRT)
    if st.get("ultima") and agora - datetime.fromisoformat(st["ultima"]) < timedelta(hours=intervalo_h):
        return 0
    if str(_load(RADAR, {}).get("pausado_ate", "")) > agora.strftime("%Y-%m-%d"):
        print("[eventos] leitura de perfis em pausa (sem permissão da Meta).")
        return 0
    hoje = agora.date().isoformat()
    dias_pt = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
    hoje_txt = f"{dias_pt[agora.weekday()]}, {agora:%d/%m/%Y}"
    vistos, invalidos = set(st.get("vistos", [])), set(_load(RADAR, {}).get("invalidos", []))
    novos = 0
    for p in perfis:
        if p in invalidos:
            continue
        try:
            d = _discovery(p)
        except Exception as e:
            if _sem_permissao(e):
                print("[eventos] a Meta recusou a leitura:", str(e)[:140])
                break
            print("[eventos] pulei", p, str(e)[:120])
            continue
        for x in d.get("media", {}).get("data", [])[:por_perfil]:
            if x["permalink"] in vistos:
                continue
            ts = datetime.strptime(x["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
            if (datetime.now(timezone.utc) - ts).days > dias:
                continue
            vistos.add(x["permalink"])
            arte = x.get("media_url") if x.get("media_type") != "VIDEO" else x.get("thumbnail_url")
            arq = FOTOS_RADAR / f"{p.replace('.', '_')}-{x['permalink'].rstrip('/').split('/')[-1]}.jpg"
            b64 = None
            if arte:
                try:
                    b64 = _baixa_arte(arte, arq)
                except Exception as e:
                    print("[eventos] arte não baixou:", p, str(e)[:100])
            pub = ts.astimezone(BRT)
            evs = eventos_do_post(p, x.get("caption", ""), b64, hoje_txt, f"{dias_pt[pub.weekday()]}, {pub:%Y-%m-%d}")
            for e in evs:
                if str(e.get("ate") or e["data"]) < hoje:
                    continue
                e.update(perfil=p, link=x["permalink"], fonte="Instagram")
                from events import fora_de_cascavel
                if fora_de_cascavel(e):
                    print(f"[eventos] @{p}: {e['nome']} é de outra cidade, descartado")
                    continue
                if b64:
                    e["img"] = arq.relative_to(ROOT).as_posix()
                # mesmo perfil e mesmo dia = mesmo evento (a casa posta o mesmo show 2 ou 3 vezes): fica a versão mais completa
                igual = [y for y in st["eventos"] if y.get("perfil") == p and y.get("data") == e["data"]]
                if igual and sum(bool(igual[0].get(k)) for k in ("hora", "preco", "info", "ate")) > sum(bool(e.get(k)) for k in ("hora", "preco", "info", "ate")):
                    continue
                st["eventos"] = [y for y in st["eventos"] if y not in igual]
                st["eventos"].append(e)
                novos += 1
                print(f"[eventos] @{p}: {e['data']} {e.get('hora', '')} {e['nome']}")
            if not evs and arq.exists():
                arq.unlink()  # post sem evento: não guarda a arte
    # limpa o que já passou (e a arte dele)
    vivos = [e for e in st["eventos"] if str(e.get("ate") or e.get("data")) >= hoje]
    _limpa_artes(st["eventos"], vivos)
    st.update(eventos=vivos, vistos=list(vistos)[-1500:], ultima=agora.isoformat(timespec="minutes"))
    _save(EVENTOS_AUTO, st)
    print(f"[eventos] {novos} evento(s) novo(s); {len(vivos)} na lista")
    return novos
