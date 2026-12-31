"""Coleta o que está acontecendo em Cascavel nas fontes, filtra o tema e tira o que já foi postado."""
import hashlib
import html as _h
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import feedparser
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "seen.json"
ASSUNTOS = ROOT / "state" / "assuntos.json"  # quando cada manchete apareceu pela 1ª vez
LOCAIS = ["cgn", "catve", "o paraná", "oparana", "radar bo", "tarobá", "taroba", "band b", "bandab", "rpc", "g1",
          "prefeitura de cascavel", "cascavel.pr.gov", "câmara de cascavel", "aen", "agência estadual", "bem paraná",
          "tribuna", "gazeta do povo", "massa news", "ric", "cbn cascavel"]
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept-Language": "pt-BR,pt;q=0.9"}


def load_cfg():
    return yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))


def _seen() -> dict:
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def mark_seen(keys: list[str]):
    s = _seen()
    now = int(time.time())
    for k in keys:
        s[k] = now
    s = {k: v for k, v in s.items() if now - v < 30 * 86400}
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(s, indent=1))


def key_for(title: str) -> str:
    norm = re.sub(r"[^a-z0-9 ]", "", title.lower())
    norm = " ".join(sorted(set(norm.split())))[:200]
    return hashlib.sha1(norm.encode()).hexdigest()[:16]


GOOGLE = {"falhas": 0}  # nesta rodada: depois de 2 recusas seguidas, as buscas vão direto para o Bing


def bing_de(url: str) -> list:
    """A mesma busca do Google Notícias no Bing Notícias (sem o "when:2d": a idade é conferida depois, pela data de cada item).
    O Bing devolve zero para "Cascavel (temporal OR granizo OR ...)": vira uma busca simples para cada um dos 5 primeiros termos."""
    from urllib.parse import parse_qs, quote_plus, urlparse
    q = re.sub(r"\s*\bwhen:\d+[dhy]\b", "", parse_qs(urlparse(url).query).get("q", [""])[0]).strip()
    m = re.search(r"\(([^)]*\bOR\b[^)]*)\)", q)
    qs = [q]
    if m:
        base = (q[:m.start()] + " " + q[m.end():]).strip()
        qs = [f"{base} {'' if 'site:' in t else 'Paraná '}{t.strip()}".strip() for t in m.group(1).split(" OR ")[:5]]
    return [f"https://www.bing.com/news/search?q={quote_plus(x)}&format=rss&setlang=pt-BR&cc=BR" for x in qs]


def _do_bing(url: str):
    """Junta as buscas do Bing num feed só, sem título repetido nem o lixo "Adicionar a Fontes Preferidas"."""
    feed, vistos = None, set()
    for u in bing_de(url):
        r = requests.get(u, headers=UA, timeout=20)
        if r.status_code != 200:
            raise RuntimeError(f"Google e Bing recusaram ({r.status_code})")
        f = feedparser.parse(r.content)
        bons = [e for e in f.entries if (t := e.get("title", "").strip().lower()) and "fontes preferidas" not in t and not (t in vistos or vistos.add(t))]
        if feed is None:
            feed = f
            feed.entries = bons
        else:
            feed.entries += bons
    return feed


def _fetch_feed(url: str):
    google = "news.google.com" in url
    r = None
    if not google or GOOGLE["falhas"] < 2:
        for tentativa in range(2):
            if google:  # muitas buscas seguidas no Google dão erro 429 ou 503: espaça e tenta mais uma vez
                time.sleep(2 if tentativa == 0 else 12)
            r = requests.get(url, headers=UA, timeout=20)
            if not (google and r.status_code in (429, 500, 502, 503)):
                break
        if google:
            GOOGLE["falhas"] = 0 if r.status_code == 200 else GOOGLE["falhas"] + 1
    if google and (r is None or r.status_code != 200):
        # 31/12: numa rodada o Google recusou as 16 buscas e o robô ficou sem CGN, Catve, SOT, água, luz e temporal
        print("[fonte] Google recusou, busco no Bing.")
        return _do_bing(url)
    if r.status_code != 200:
        raise RuntimeError(f"o site respondeu {r.status_code}")
    return feedparser.parse(r.content)


def collect(max_age_h: int | None = None) -> list[dict]:
    cfg = load_cfg()
    kws = [k.lower() for k in cfg["palavras_chave"]]
    blocked = [b.lower() for b in cfg.get("bloqueados", [])]
    max_age = (max_age_h or cfg["seguranca"]["idade_maxima_horas"]) * 3600
    seen = _seen()
    items, velhos = [], []
    for src in cfg["fontes"]:
        try:
            feed = _fetch_feed(src["url"])
        except Exception as e:
            print(f"[fonte falhou] {src['nome']}: {e}")
            continue
        n = 0
        for e in feed.entries[:50]:
            title = _h.unescape(e.get("title", "")).strip()
            summary = _h.unescape(re.sub("<[^>]+>", " ", e.get("summary", "")))[:700]
            text = f"{title} {summary}".lower()
            if not src.get("local") and not any(k in text for k in kws):
                continue
            if any(b in text for b in blocked):
                continue
            ts = e.get("published_parsed") or e.get("updated_parsed")
            velha = bool(ts) and time.time() - time.mktime(ts) > max_age
            if velha:
                if time.time() - time.mktime(ts) > 48 * 3600:
                    continue
                velhos.append(title)  # já circulou: serve para reconhecer notícia requentada (só volta se ainda vale, ver prioriza)
            outlet = (e.get("source") or {}).get("title", "")
            if outlet and title.endswith(f" - {outlet}"):  # o Google põe o nome do veículo no fim do título
                title = title[: -len(outlet) - 3].strip()
            if summary.strip().lower().startswith(title.lower()[:40]):  # no Google o resumo é só o título repetido
                summary = ""
            trusted = src["confiavel"] or any(v in outlet.lower() for v in LOCAIS)
            items.append({"velha": velha, "key": key_for(title), "title": title, "summary": re.sub(r"\s+", " ", summary).strip(),
                          "link": _unwrap(e.get("link")), "source": outlet or src["nome"], "trusted": trusted,
                          "published": datetime.fromtimestamp(time.mktime(ts), timezone.utc).isoformat() if ts else None})
            n += 1
        print(f"[fonte] {src['nome']}: {len(feed.entries)} itens, {n} de Cascavel")
    try:  # centenas de canais (config/canais.yaml), em paralelo
        import canais
        for i in canais.coleta():
            if any(b in f"{i['title']} {i['summary']}".lower() for b in blocked):
                continue
            vigiada = i.get("sem_data")
            velha = bool(i["ts"]) and not vigiada and time.time() - i["ts"] > max_age
            if velha:
                if time.time() - i["ts"] > 48 * 3600:
                    continue
                velhos.append(i["title"])
            items.append({"velha": velha, "key": key_for(i["title"]), "title": i["title"], "summary": "" if i["summary"].lower().startswith(i["title"].lower()[:40]) else i["summary"],
                          "link": i["link"], "source": i["nome"], "trusted": i["confiavel"],
                          "published": datetime.fromtimestamp(i["ts"], timezone.utc).isoformat() if i["ts"] and not vigiada else None})
    except Exception as e:
        print("[canais] falhou, sigo com as fontes de sempre:", str(e)[:150])
    uniq = {}
    for i in items:
        uniq.setdefault(i["key"], i)
    fresh = [i for i in uniq.values() if i["key"] not in seen]
    _memoriza([i for i in uniq.values() if not i["velha"]], velhos)
    print(f"{len(uniq)} itens do tema, {len(fresh)} novos")
    return marca_quadros(prioriza(fresh))


# ocorrência do dia a dia: o guizo não posta (só se repercutir muito)
ROTINA = re.compile(r"motocicl|\bmoto\b|batida|colis[aã]o|capota|\bpres[oa]s?\b|detid[oa]|furt|roub|agredi|agress|amea[cç]|embriag|infra[cç][oõ]es|"
                    r"desacat|medida protetiva|overdose|esfaque|facada|\bfaca\b|balead|homic[ií]dio|tr[aá]fico|apreend|assalt|perturba[cç][aã]o|"
                    r"passa mal|\bupa\b|siate|samu|socorrid|ferid[oa]|acidente|abordad[oa]|\bpm\b|pol[ií]cia|corpo de|ladr[aã]o|arrombad", re.I)
_VAZIAS = set("cascavel parana para com sem uma mais apos sobre pela pelo dos das nas nos que em de do da no na os as e o a por bairro centro "
              "cidade regiao oeste tem ser sao ate dia hoje novo nova fica natal ano fim semana domingo sabado".split())


# serviço ou novidade que continua valendo por dias
AINDA_VALE = re.compile(r"concurso|inscri[cç]|vagas? de|edital|matr[ií]cula|inaugura|abre as portas|nova loja|vacina[cç]|prazo|gr[aá]tis|gratuit", re.I)


def _chaves(t: str) -> set:
    import unicodedata
    t = unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()
    return {w[:6] for w in re.findall(r"[a-z]{4,}", t) if w not in _VAZIAS}


QUADROS = [  # assunto de serviço que se repete e o morador sempre quer: vai pro topo se o guizo não postou nos últimos dias
    {"nome": "VAGAS DA SEMANA", "re": re.compile(r"(ag[eê]ncia do trabalhador|vagas de emprego).*\d|\d.*(vagas de emprego|ag[eê]ncia do trabalhador)", re.I), "ja": re.compile(r"vagas? (de emprego|abert)|ag[eê]ncia do trabalhador|\d vagas", re.I), "dias": 6},
]


def marca_quadros(items: list[dict], hist=None) -> list[dict]:
    """Põe na frente a notícia que rende quadro fixo (ex.: ~1.500 vagas por semana na Agência do Trabalhador: até 28/12 o guizo
    nunca tinha dado). Só Cascavel; não repete dentro do prazo."""
    if hist is None:
        try:
            hist = json.loads((ROOT / "state" / "history.json").read_text(encoding="utf-8"))
        except Exception:
            hist = []
    from datetime import timedelta
    for q in QUADROS:
        corte = (datetime.now(timezone.utc) - timedelta(days=q["dias"])).strftime("%Y%m%d-%H%M")
        if any(str(h.get("quando", "")) >= corte and q["ja"].search(str(h.get("titulo", "")).replace("*", "")) for h in hist):
            continue
        for i in items:
            if q["re"].search(i["title"]) and "cascavel" in (i["title"] + i.get("summary", "")).lower():
                i["quadro"] = q["nome"]
    return sorted(items, key=lambda i: not i.get("quadro"))


def prioriza(items: list[dict]) -> list[dict]:
    """Junta as matérias do mesmo assunto (no máximo 3 de cada), conta quantas falam dele e joga o B.O. do dia para o fim.
    27/12: a falta de água do Natal estava em 9 matérias e o guizo não falou nada."""
    grupos = []
    for i in items:
        c = _chaves(i["title"])
        g = next((g for g in grupos if len(c & g["c"]) >= 2), None)
        if g:
            g["it"].append(i)
        else:
            grupos.append({"c": c, "it": [i]})
    out = []
    for g in grupos:
        n = len(g["it"])
        rotina = sum(bool(ROTINA.search(i["title"])) for i in g["it"]) > n / 2
        # notícia de ontem só volta se o assunto segue vivo (3+ matérias) ou se é serviço que ainda vale
        g["it"] = [i for i in g["it"] if not i.get("velha") or (not rotina and (n >= 3 or AINDA_VALE.search(i["title"])))]
        g["it"].sort(key=lambda i: bool(i.get("velha")))
        if not g["it"]:
            continue
        for i in g["it"][:3]:
            i["materias"] = n
        out.append((1 if rotina else 0, -n, g["it"][:3]))
    out.sort(key=lambda x: (x[0], x[1]))
    return [i for _, _, it in out for i in it]


def _memoriza(items: list[dict], velhos: list[str]):
    mem = json.loads(ASSUNTOS.read_text()) if ASSUNTOS.exists() else {}
    now = int(time.time())
    for i in items:
        mem.setdefault(i["key"], {"t": i["title"], "em": now})
    for t in velhos:
        mem.setdefault(key_for(t), {"t": t, "em": now - 24 * 3600})
    mem = {k: v for k, v in mem.items() if now - v["em"] < 3 * 86400}
    ASSUNTOS.parent.mkdir(exist_ok=True)
    ASSUNTOS.write_text(json.dumps(mem, ensure_ascii=False))


def ja_circulou(horas: int = 6) -> list[str]:
    """Manchetes que já estavam rodando há mais de `horas` (nos sites ou nas páginas grandes da cidade)."""
    mem = json.loads(ASSUNTOS.read_text()) if ASSUNTOS.exists() else {}
    now = int(time.time())
    antigos = sorted((v for v in mem.values() if now - v["em"] > horas * 3600), key=lambda v: -v["em"])
    out = [f"(site, há {int((now - v['em']) / 3600)}h) {v['t']}" for v in antigos[:60]]
    try:
        from radar import concorrencia
        out += concorrencia()
    except Exception as e:
        print("[concorrência] não deu para ler:", str(e)[:120])
    return out


def _unwrap(url: str) -> str:
    """Links do Bing Notícias vêm com o endereço real no parâmetro url=."""
    if url and "bing.com" in url:
        from urllib.parse import parse_qs, urlparse
        q = parse_qs(urlparse(url).query)
        if q.get("url"):
            return q["url"][0]
    return url


def resolve(url: str) -> str:
    """Links do Google Notícias escondem o endereço real da matéria: decodifica para chegar no site."""
    url = _unwrap(url)
    if url and "news.google." in url:
        try:
            from googlenewsdecoder import gnewsdecoder
            r = gnewsdecoder(url, interval=1)
            if r.get("status") and r.get("decoded_url"):
                return r["decoded_url"]
        except Exception as e:
            print("[google news] não decodificou:", e)
    return url


def _og_image(url: str) -> str | None:
    try:
        r = requests.get(url, headers=UA, timeout=12)
        m = (re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', r.text)
             or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', r.text))
        return _h.unescape(m.group(1)) if m else None
    except Exception:
        return None


def og_image(url: str) -> str | None:
    """Foto da matéria. Ignora logos e imagens genéricas (viram fundo feio na arte)."""
    url = resolve(url)
    if not url or "news.google." in url:
        return None
    img = _og_image(url)
    if img and not any(b in img.lower() for b in ("google", "logo", "favicon", "placeholder", "default", "padrao", "avatar")):
        return img
    return None


_RUIM = ("google", "logo", "favicon", "placeholder", "default", "padrao", "avatar", "banner", "anuncio", "publicidade",
         "icon", "sprite", "pixel", "whatsapp", "facebook", "instagram", "twitter", "selo", "assinatura", "colunista", "autor")


def article_images(url: str, n: int = 4) -> list[str]:
    """Fotos de dentro da matéria (além da og:image): a IA escolhe a melhor depois.
    Só pega imagem grande do corpo do texto; logo, anúncio, ícone e foto de colunista ficam de fora."""
    try:
        url = resolve(url)
        if not url or "news.google." in url:
            return []
        from urllib.parse import urljoin
        r = requests.get(url, headers=UA, timeout=12)
        page = re.sub(r"(?is)<(script|style|nav|footer|header|aside|form)[^>]*>.*?</\1>", " ", r.text)
        corpo = re.search(r"(?is)<article[^>]*>(.*?)</article>", page)
        page = corpo.group(1) if corpo else page
        out = []
        for tag in re.findall(r"(?is)<img[^>]+>", page):
            m = (re.search(r'data-(?:lazy-)?src=["\']([^"\']+)', tag) or re.search(r'\ssrc=["\']([^"\']+)', tag))
            src = m.group(1) if m else None
            if not src or src.startswith("data:"):
                continue
            src = urljoin(url, _h.unescape(src))
            low = src.lower()
            if any(b in low for b in _RUIM) or low.endswith((".svg", ".gif")):
                continue
            w = re.search(r'width=["\']?(\d+)', tag)
            if w and int(w.group(1)) < 400:
                continue
            if src not in out:
                out.append(src)
            if len(out) >= n:
                break
        return out
    except Exception:
        return []


def article_text(url: str) -> str:
    """Texto corrido da matéria (parágrafos e listas)."""
    try:
        url = resolve(url)
        r = requests.get(url, headers=UA, timeout=15)
        if r.status_code != 200:  # página de bloqueio não é matéria
            print("Matéria não abriu:", r.status_code, url[:80])
            return ""
        page = re.sub(r"(?is)<(script|style|nav|footer|header|aside|form)[^>]*>.*?</\1>", " ", r.text)
        parts = re.findall(r"(?is)<(?:p|li|h2|h3)[^>]*>(.*?)</(?:p|li|h2|h3)>", page)
        txt = [_h.unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in parts]
        return "\n".join(t for t in txt if len(t) > 25)
    except Exception:
        return ""


def materias_sobre(titulo: str, n: int = 4) -> list[str]:
    """Outras matérias sobre o mesmo assunto (Bing Notícias), já com o texto inteiro e a data de publicação na frente.
    Serve quando a matéria escolhida não abre ou não diz o básico: o Show Rural 2027 saiu sem data (25/12)."""
    import unicodedata
    from urllib.parse import quote_plus
    norm = lambda t: unicodedata.normalize("NFKD", str(t).lower()).encode("ascii", "ignore").decode()
    chave = [p for p in re.findall(r"[a-z0-9]{3,}", norm(titulo.replace("*", ""))) if p not in ("com", "para", "pra", "tem", "vai", "ter", "cascavel", "que", "dos", "das")][:6]
    out = []
    try:
        feed = _fetch_feed(f"https://www.bing.com/news/search?q={quote_plus(' '.join(chave) + ' Cascavel')}&format=rss&setlang=pt-BR")
        for e in feed.entries[:10]:
            cab = norm(e.get("title", "") + " " + e.get("summary", ""))
            if sum(p in cab for p in chave) < max(2, (len(chave) + 1) // 2):
                continue
            txt = article_text(_unwrap(e.get("link", "")))
            if len(txt) > 300:
                out.append(f"[publicada em {e.get('published', 'data desconhecida')}] {e.get('title', '')}\n{txt}")
            if len(out) >= n:
                break
    except Exception as ex:
        print("Busca de outras matérias falhou:", str(ex)[:150])
    return out


def stock_photo(query: str) -> tuple[str | None, str]:
    """Foto genérica de licença aberta (Openverse, sem chave) quando a notícia não tem foto própria."""
    if not query:
        return None, ""
    try:
        r = requests.get("https://api.openverse.org/v1/images/", headers=UA, timeout=20,
                         params={"q": query, "license_type": "commercial", "page_size": 20, "mature": "false"})
        for it in r.json().get("results", []):
            if (it.get("width") or 0) >= 1000 and (it.get("height") or 0) >= 700 and it.get("url"):
                autor = (it.get("creator") or "").strip()[:40]
                return it["url"], f"Foto ilustrativa: {autor + ' / ' if autor else ''}{(it.get('license') or 'cc').upper()}"
    except Exception as e:
        print("Foto genérica falhou:", e)
    return None, ""


def stock_photos(query: str, n: int = 3) -> list[tuple[str, str]]:
    """Várias fotos ilustrativas de licença aberta (Openverse) para o mesmo tema, uma para cada slide."""
    out = wiki_photos(query, n)  # acervo livre, sem limite por dia; o Openverse sem cadastro só dá 10 buscas por dia (27/12)
    if len(out) >= n:
        return out
    for q in _buscas_curtas(query)[:2]:  # busca comprida costuma vir vazia ("heat wave sun hot sky city", 23/12): encurta até achar
        try:
            r = requests.get("https://api.openverse.org/v1/images/", headers=UA, timeout=20,
                             params={"q": q, "license_type": "commercial", "page_size": 20, "mature": "false"})
            for it in r.json().get("results", []):
                if (it.get("width") or 0) >= 1000 and (it.get("height") or 0) >= 700 and it.get("url") and it["url"] not in [u for u, _ in out]:
                    # licença livre pede o nome do autor; vai no crédito minúsculo
                    autor = (it.get("creator") or "").strip()[:30]
                    lic = (it.get("license") or "").upper()
                    out.append((it["url"], "Imagem ilustrativa" + (f": {autor} / CC {lic}" if autor and lic not in ("CC0", "PDM") else "")))
                if len(out) >= n:
                    return out
        except Exception as e:
            print("Fotos ilustrativas falharam:", e)
    return out


def _buscas_curtas(query: str) -> list[str]:
    p = (query or "").split()
    vistas = []
    for q in (" ".join(p), " ".join(p[:3]), " ".join(p[:2]), " ".join(p[-2:])):
        if q and q not in vistas:
            vistas.append(q)
    return vistas


TEMPO_BUSCAS = {  # foto ilustrativa por tipo de evento de tempo (sem pessoas, sem marca)
    "alag": ["flooded street", "flood water houses", "heavy rain street"],
    "granizo": ["hail storm", "hailstones ground", "storm clouds"],
    "vend": ["fallen tree storm", "storm wind trees", "storm damage"],
    "raio": ["lightning storm city", "thunderstorm night", "storm clouds"],
    "frio": ["frost grass morning", "cold fog city", "frozen leaves"],
    "calor": ["heat wave sun", "hot sun sky", "summer heat city"],
    "": ["heavy rain street", "storm clouds city", "rain drops window"],
}


def fotos_tempo(texto: str, n: int = 3) -> list[tuple[str, str]]:
    """Fotos genéricas de temporal/chuva/frio para notícia de tempo sem foto própria (crédito 'Foto ilustrativa')."""
    t = texto.lower()
    chave = next((k for k in ("alag", "granizo", "vend", "raio", "frio", "calor") if k in t or (k == "alag" and "enchente" in t)
                  or (k == "vend" and ("árvore" in t or "arvore" in t))), "")
    fotos = []
    for q in TEMPO_BUSCAS[chave]:
        for f in stock_photos(q, 2):
            if f[0] not in [x[0] for x in fotos]:
                fotos.append(f)
                break
        if len(fotos) >= n:
            break
    if len(fotos) < n:
        w = wiki_photo({"alag": "flood street", "granizo": "hail", "vend": "storm damage tree", "raio": "lightning",
                        "frio": "frost", "calor": "heat wave"}.get(chave, "heavy rain street"))
        if w[0]:
            fotos.append(w)
    return fotos[:n]


def banco_fotos(texto: str, pasta=ROOT / "media" / "banco", so_lugar=False) -> list[tuple[str, str]]:
    """Fotos reais do nosso banco (config/banco_fotos.yaml) para o assunto do texto: (file-uri, crédito).
    so_lugar = só os temas marcados "real" (foto do próprio lugar de Cascavel: Zoo, Lago, Teatro, Autódromo...)."""
    try:
        temas = yaml.safe_load((ROOT / "config" / "banco_fotos.yaml").read_text(encoding="utf-8")) or []
        cred = json.loads((pasta / "creditos.json").read_text(encoding="utf-8")) if (pasta / "creditos.json").exists() else {}
    except Exception as e:
        print("Banco de fotos:", str(e)[:120])
        return []
    for t in temas:
        if so_lugar and not t.get("real"):
            continue
        if re.search(t["termos"], texto, re.I):
            fs = [f for f in sorted(pasta.glob(f"{t['tema']}-*.jpg")) if f.stem not in (t.get("fora") or [])]
            if fs:
                return [(f.resolve().as_uri(), cred.get(f.stem, "Imagem ilustrativa")) for f in fs]
    return []


def baixa_banco(pasta=ROOT / "media" / "banco"):
    """Baixa do Wikimedia Commons as fotos escolhidas em config/banco_fotos.yaml que ainda não temos."""
    import io
    from PIL import Image
    ag = {"User-Agent": "guizo-bot/1.0 (https://www.instagram.com/guizocascavel)"}
    pasta.mkdir(parents=True, exist_ok=True)
    arq = pasta / "creditos.json"
    cred = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}
    for t in yaml.safe_load((ROOT / "config" / "banco_fotos.yaml").read_text(encoding="utf-8")) or []:
        for n, nome in enumerate(t.get("arquivos") or [], 1):
            out = pasta / f"{t['tema']}-{n}.jpg"
            if out.exists():
                continue
            if nome.startswith("local:"):  # foto que já está em media/ia
                orig = ROOT / "media" / "ia" / nome[6:]
                if orig.exists():
                    out.write_bytes(orig.read_bytes())
                    ia = ROOT / "media" / "ia" / "creditos.json"
                    cred[out.stem] = (json.loads(ia.read_text(encoding="utf-8")) if ia.exists() else {}).get(orig.stem, "Imagem ilustrativa")
                continue
            try:
                time.sleep(3)  # o Commons limita quem baixa em sequência
                p = requests.get("https://commons.wikimedia.org/w/api.php", timeout=25, headers=ag, params={
                    "action": "query", "format": "json", "titles": "File:" + nome, "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1600})
                ii = next(iter(p.json()["query"]["pages"].values()))["imageinfo"][0]
                meta = ii.get("extmetadata") or {}
                limpo = lambda k: _h.unescape(re.sub(r"<[^>]+>", "", (meta.get(k) or {}).get("value", ""))).strip()
                time.sleep(3)
                im = Image.open(io.BytesIO(requests.get(ii.get("thumburl") or ii["url"], timeout=40, headers=ag).content)).convert("RGB")
                im.save(out, quality=88)
                cred[out.stem] = f"{'Foto' if t.get('real') else 'Imagem ilustrativa'}: {limpo('Artist')[:32] or 'Wikimedia'} / {limpo('LicenseShortName') or 'CC'}"
                print("Banco:", out.name, im.size, cred[out.stem])
            except Exception as e:
                print("Banco falhou:", nome[:60], str(e)[:120])
    arq.write_text(json.dumps(cred, ensure_ascii=False, indent=1), encoding="utf-8")


def wiki_photo(query: str) -> tuple[str | None, str]:
    """Foto de licença livre do Wikimedia Commons (bicho, planta, objeto específico da notícia)."""
    f = wiki_photos(query, 1)
    return f[0] if f else (None, "")


def wiki_photos(query: str, n: int = 4, minimo: int = 1000) -> list[tuple[str, str]]:
    """Várias fotos de licença livre do Wikimedia Commons. O crédito leva o autor e a licença (a CC exige)."""
    out = []
    if not query:
        return out
    try:
        r = requests.get("https://commons.wikimedia.org/w/api.php", timeout=20,
                         headers={"User-Agent": "guizo-bot/1.0 (instagram.com/guizocascavel)"},
                         params={"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
                                 "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": 30, "prop": "imageinfo",
                                 "iiprop": "url|size|extmetadata|mime", "iiurlwidth": 1600})
        pages = sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        for pg in pages:
            ii = (pg.get("imageinfo") or [{}])[0]
            if ii.get("mime") not in ("image/jpeg", "image/png") or (ii.get("width") or 0) < minimo or (ii.get("height") or 0) < 700:
                continue
            meta = ii.get("extmetadata") or {}
            lic = re.sub(r"<[^>]+>", "", (meta.get("LicenseShortName") or {}).get("value", "")).strip()
            if not lic or "fair use" in lic.lower() or "non-free" in lic.lower():
                continue
            autor = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", "")).strip()[:30]
            out.append((ii.get("thumburl") or ii["url"], f"Foto ilustrativa: {autor + ' / ' if autor else ''}Wikimedia · {lic}"))
            if len(out) >= n:
                break
    except Exception as e:
        print("Foto Wikimedia falhou:", e)
    return out


def event_photo(nome: str) -> tuple[str | None, str]:
    """Foto real do evento: procura uma notícia sobre ele (Bing Notícias) e usa a foto da matéria."""
    from urllib.parse import quote_plus
    try:
        feed = _fetch_feed(f"https://www.bing.com/news/search?q={quote_plus(nome + ' Cascavel')}&format=rss&setlang=pt-BR")
        import unicodedata
        norm = lambda t: unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()
        chave = [w for w in re.findall(r"[a-z0-9]{4,}", norm(nome)) if w not in ("cascavel", "show", "festa", "evento", "hoje")]
        for e in feed.entries[:5]:
            # só aceita matéria que fala MESMO desse evento (senão vira foto de outro show)
            tit = norm(e.get("title", "") + " " + e.get("summary", ""))
            if chave and sum(w in tit for w in chave) < max(1, (len(chave) + 1) // 2):
                continue
            link = _unwrap(e.get("link", ""))
            img = og_image(link) if link else None
            if img:
                from urllib.parse import urlparse
                return img, f"Foto: divulgação/{urlparse(link).netloc.replace('www.', '')}"
    except Exception as ex:
        print("Foto do evento falhou:", nome, ex)
    return None, ""
