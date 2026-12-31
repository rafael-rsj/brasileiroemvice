"""Lê os canais de config/canais.yaml (centenas) a cada rodada, em paralelo e sem IA. Três jeitos, do melhor para o pior:
rss    = feed do próprio site (geral ou já filtrado por Cascavel);
pagina = site sem feed: guarda os títulos dos links e avisa só o que apareceu de novo desde a última olhada;
google = site que barra robô: vai junto de outros 7 numa busca só do Google Notícias (site:a OR site:b ...)."""
import concurrent.futures as cf
import hashlib
import html as _h
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus, urljoin

import feedparser
import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
CANAIS = ROOT / "config" / "canais.yaml"
PAGINAS = ROOT / "state" / "paginas.json"   # títulos já vistos em cada página vigiada
SAUDE = ROOT / "state" / "canais.json"      # quem respondeu e quantas falhas seguidas
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept-Language": "pt-BR,pt;q=0.9"}
POR_BUSCA = 8          # sites por busca no Google
GOOGLE_POR_RODADA = 8  # buscas do Google por rodada; o resto fica para a próxima (rodízio)
MAX_FALHAS = 12        # falhou 12 vezes seguidas: passa a tentar 1 vez por dia
MENU = re.compile(r"leia mais|saiba mais|clique aqui|pol[ií]tica de|termos de|fale conosco|acess(e|ar|ibilidade)|ver (mais|tod)|assine|publicidade|cookies|"
                  r"whatsapp|instagram|facebook|youtube|newsletter|cadastre|entrar|login|voltar|p[aá]gina inicial|ir para", re.I)
OUTRA = re.compile(r"cear[aá]|fortaleza|cascavel[ -/(]+ce\b|cobra cascavel|picad[ao] (de|por) cascavel|serpente(?! tricolor)|filhotes? de cascavel|veneno", re.I)


def _json(p, d):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return d


def lista():
    return (yaml.safe_load(CANAIS.read_text(encoding="utf-8")) or []) if CANAIS.exists() else []


def _limpa(t):
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", " ", t or ""))).strip()


def _get(url, t=12):
    r = requests.get(url, headers=UA, timeout=t)
    if r.status_code != 200:
        raise RuntimeError(f"respondeu {r.status_code}")
    return r


def le_rss(c):
    out = []
    for e in feedparser.parse(_get(c["url"]).content).entries[:40]:
        ts = e.get("published_parsed") or e.get("updated_parsed")
        out.append({"title": _limpa(e.get("title")), "summary": _limpa(e.get("summary"))[:700], "link": e.get("link", ""), "ts": time.mktime(ts) if ts else None})
    return out


def titulos(html, base):
    """Links com cara de manchete: texto de 28 a 200 letras, 5 palavras ou mais, fora de menu e rodapé."""
    out, ja = [], set()
    for href, dentro in re.findall(r'<a\b[^>]*?href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', html, re.S | re.I):
        t = _limpa(dentro)
        if not 28 <= len(t) <= 200 or len(t.split()) < 5 or MENU.search(t) or t.lower() in ja or href.startswith(("mailto", "tel", "javascript")):
            continue
        ja.add(t.lower())
        out.append((t, urljoin(base, _h.unescape(href))))
    return out[:80]


def le_pagina(c, vistos):
    """Só o que é novo. Na 1ª vez apenas memoriza (senão notícia velha viraria nova). Devolve (itens, marcas)."""
    r = _get(c["url"])
    marca = lambda t: hashlib.sha1(t.lower().encode()).hexdigest()[:10]
    ts = titulos(r.text, r.url)
    novos = [] if vistos is None else [{"title": t, "summary": "", "link": u, "ts": time.time(), "sem_data": True} for t, u in ts if marca(t) not in vistos]
    return novos, list(dict.fromkeys([marca(t) for t, _ in ts] + list(vistos or [])))[:160]


def grupos_google(cs, vez):
    """Junta os sites de 8 em 8 e escolhe as buscas desta rodada (rodízio)."""
    g = [cs[i:i + POR_BUSCA] for i in range(0, len(cs), POR_BUSCA)]
    if len(g) <= GOOGLE_POR_RODADA:
        return g
    ini = (vez * GOOGLE_POR_RODADA) % len(g)
    return (g + g)[ini:ini + GOOGLE_POR_RODADA]


def url_google(grupo, dias=2):
    q = "Cascavel (" + " OR ".join("site:" + c["url"] for c in grupo) + f") when:{dias}d"
    return "https://news.google.com/rss/search?q=" + quote_plus(q) + "&hl=pt-BR&gl=BR&ceid=BR:pt-419"


def coleta(gravar=True):
    """Itens crus de todos os canais: nome, título, resumo, link, horário, se é local e se é confiável."""
    cs = lista()
    if not cs:
        return []
    saude, pags, agora = _json(SAUDE, {}), _json(PAGINAS, {}), time.time()
    vez = saude.get("_vez", 0)
    descansa = lambda c: (s := saude.get(c["nome"], {})).get("falhas", 0) >= MAX_FALHAS and agora - s.get("em", 0) < 86400
    ativos = [c for c in cs if not descansa(c)]
    out, ok, ruins = [], 0, []

    def poe(c, itens):
        for i in itens:
            txt = f"{i['title']} {i['summary']}"
            if len(i["title"]) < 12 or OUTRA.search(txt) or not (c.get("local") or "cascavel" in txt.lower()):
                continue
            out.append({**i, "nome": c["nome"], "confiavel": bool(c.get("confiavel", True)), "local": bool(c.get("local"))})

    def um(c):
        try:
            return c, (le_rss(c), None) if c["tipo"] == "rss" else le_pagina(c, pags.get(c["nome"])), None
        except Exception as e:
            return c, None, str(e)[:80]

    with cf.ThreadPoolExecutor(24) as ex:
        for c, r, erro in ex.map(um, [c for c in ativos if c["tipo"] in ("rss", "pagina")]):
            if erro:
                saude[c["nome"]] = {"falhas": saude.get(c["nome"], {}).get("falhas", 0) + 1, "em": int(agora), "erro": erro}
                ruins.append(c["nome"])
                continue
            saude.pop(c["nome"], None)
            ok += 1
            if r[1] is not None:
                pags[c["nome"]] = r[1]
            poe(c, r[0])
    gs = grupos_google([c for c in cs if c["tipo"] == "google"], vez)
    for g in gs:
        try:
            time.sleep(1.5)
            from news import _fetch_feed, _unwrap  # se o Google recusar, faz a mesma busca no Bing
            for e in _fetch_feed(url_google(g)).entries[:60]:
                src = e.get("source") or {}
                dom = src.get("href", "") or _unwrap(e.get("link", ""))
                c = next((c for c in g if c["url"].split("/")[0] in dom), g[0] if src else None)
                if not c:  # no Bing vem matéria de site que não é canal nosso: não empresta o nome nem a confiança de ninguém
                    continue
                t = _limpa(e.get("title"))
                if src.get("title") and t.endswith(" - " + src["title"]):
                    t = t[:-len(src["title"]) - 3].strip()
                ts = e.get("published_parsed")
                poe(c, [{"title": t, "summary": "", "link": _unwrap(e.get("link", "")), "ts": time.mktime(ts) if ts else None}])
            ok += len(g)
        except Exception as e:
            print("[canais] busca do Google falhou:", str(e)[:80])
            if "429" in str(e) or "503" in str(e):
                break
    saude["_vez"], saude["_resumo"] = vez + 1, {"em": datetime.now(timezone.utc).isoformat(timespec="minutes"), "canais": len(cs), "lidos": ok, "falharam": len(ruins)}
    if gravar:
        SAUDE.parent.mkdir(exist_ok=True)
        SAUDE.write_text(json.dumps(saude, ensure_ascii=False), encoding="utf-8")
        PAGINAS.write_text(json.dumps(pags, ensure_ascii=False), encoding="utf-8")
    print(f"[canais] {len(cs)} canais: {ok} lidos agora, {len(ruins)} falharam, {len(out)} itens" + (f" (falhas: {', '.join(ruins[:12])})" if ruins else ""))
    return out
