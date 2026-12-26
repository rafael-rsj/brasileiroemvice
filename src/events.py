"""Lê as páginas de agenda de Cascavel (com navegador, porque muitas montam a lista via JavaScript)
e devolve o texto de cada uma para a IA montar a agenda do fim de semana."""
import re

from playwright.sync_api import sync_playwright

from news import _fetch_feed, load_cfg


# Fotos dos cards de evento (banner da divulgação), com o texto do card para a IA casar com o evento certo
IMGS_JS = """() => [...document.images].filter(i => (i.naturalWidth || i.width) >= 300)
  .map(i => { const a = i.closest('a') || i.parentElement; let src = i.currentSrc || i.src;
    return {src, link: (i.closest('a') || {}).href || '', t: ((i.alt || '') + ' ' + (a ? a.innerText : '')).replace(/\\s+/g, ' ').trim().slice(0, 90)} })
  .filter(x => x.src.startsWith('http') && !/logo|icon|avatar|sprite|banner-app/i.test(x.src))"""


def read_sources(max_chars: int = 9000) -> list[dict]:
    cfg = load_cfg()
    out = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(locale="pt-BR", user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
        pg = ctx.new_page()
        for src in cfg.get("agenda", []):
            try:
                if "news.google." in src["url"] or "bing.com/news" in src["url"]:
                    feed = _fetch_feed(src["url"])
                    txt = "\n".join(f"- {e.get('title', '')}" for e in feed.entries[:40])
                    # cada notícia vira um "card": a foto da matéria (quase sempre do próprio evento) é buscada depois
                    imgs = [{"src": "", "link": e.get("link", ""), "t": e.get("title", "")[:90]} for e in feed.entries[:40]]
                else:
                    pg.goto(src["url"], timeout=45000, wait_until="domcontentloaded")
                    pg.wait_for_timeout(4000)
                    for _ in range(3):  # rola para carregar mais eventos
                        pg.mouse.wheel(0, 4000)
                        pg.wait_for_timeout(1200)
                    txt = pg.inner_text("body")
                    imgs = pg.evaluate(IMGS_JS)
                from writer import limpa
                txt, imgs = limpa(re.sub(r"\n{2,}", "\n", txt)[:max_chars]), limpa(imgs)
                print(f"[agenda] {src['nome']}: {len(txt)} caracteres")
                if len(txt) > 200:
                    out.append({"fonte": src["nome"], "url": src["url"], "texto": txt,
                                "imagens": imgs[:40]})
            except Exception as e:
                print(f"[agenda falhou] {src['nome']}: {e}")
        b.close()
    out[:0] = _radar()
    return out


def fora_de_cascavel(e: dict) -> bool:
    """True se o evento é de outra cidade (termos em config fora_de_cascavel: Toledo, Foz, Terrazzo, Empório...)."""
    from pathlib import Path
    import yaml, json
    try:
        termos = yaml.safe_load((Path(__file__).resolve().parent.parent / "config" / "settings.yaml").read_text(encoding="utf-8")).get("fora_de_cascavel") or []
    except Exception:
        termos = []
    txt = " ".join(str(e.get(k, "")) for k in ("perfil", "nome", "titulo", "onde", "info", "local", "link")).lower() + " "
    return any(str(t).lower() in txt for t in termos)


def _radar() -> list[dict]:
    """Eventos e promoções que o radar do guizo achou no Instagram/Facebook dos lugares (config/eventos_radar.yaml),
    com a arte original salva no repositório. Entram primeiro: são os mais confiáveis e com a foto certa."""
    from datetime import datetime, timedelta, timezone
    from pathlib import Path
    import yaml
    f = Path(__file__).resolve().parent.parent / "config" / "eventos_radar.yaml"
    if not f.exists():
        return []
    hoje = datetime.now(timezone(timedelta(hours=-3))).date().isoformat()  # dia de Brasília (o servidor roda em UTC: às 21h já era "amanhã" e o evento de hoje sumia)
    evs = [e for e in (yaml.safe_load(f.read_text(encoding="utf-8")) or []) if str(e.get("ate") or e.get("data") or "9999") >= hoje]
    # eventos tirados automaticamente dos posts das casas (radar.eventos_dos_perfis). O cadastro manual ganha do automático.
    import json
    raiz = Path(__file__).resolve().parent.parent
    try:
        auto = json.loads((raiz / "state" / "eventos_auto.json").read_text(encoding="utf-8")).get("eventos", [])
    except Exception:
        auto = []
    manuais = {(str(e.get("perfil", "")).lstrip("@"), str(e.get("data"))) for e in evs}
    for e in auto:
        if str(e.get("ate") or e.get("data")) < hoje or (e.get("perfil"), e.get("data")) in manuais:
            continue
        e = dict(e)
        if e.get("img") and not str(e["img"]).startswith(("http", "file:")):
            e["img"] = (raiz / e["img"]).as_uri() if (raiz / e["img"]).exists() else None
        evs.append(e)
    from revisor import bloqueado
    evs = [e for e in evs if not fora_de_cascavel(e) and not bloqueado(e)]
    if not evs:
        return []
    txt = "\n".join(f"- {e.get('nome')}: {e.get('data', '')}{' até ' + str(e['ate']) if e.get('ate') else ''} {e.get('hora', '')} · {e.get('onde', '')} · {e.get('info', '')}"
                    f"{' · ' + e['preco'] if e.get('preco') else ''}"
                    f"{' (perfil: ' + e['perfil'] + ')' if e.get('perfil') else ''}" for e in evs)
    imgs = [{"src": e["img"], "link": "", "t": e.get("nome", "")[:90]} for e in evs if e.get("img")]
    print(f"[agenda] radar guizo: {len(evs)} eventos/promos")
    return [{"fonte": "radar guizo (Instagram/Facebook dos estabelecimentos)", "url": "", "texto": txt, "imagens": imgs}]
