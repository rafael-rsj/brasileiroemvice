"""Artes do guizo (feed 1080x1350 e story 1080x1920), desenhadas em HTML e fotografadas com Playwright.

Identidade: preto #111, amarelo guizo #FFD21F, vermelho alerta #FF4D2E, papel #F4F1EA, fonte Montserrat Black.
"""
import html
import re
from pathlib import Path

import requests
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
FONTS = ROOT / "assets" / "fonts"
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"
Y, K, R, P = "#FFD21F", "#111111", "#FF4D2E", "#F4F1EA"
HANDLE = "@guizocascavel"

GUIZO = """<svg width="{w}" height="{h}" viewBox="0 0 200 260" style="color:{c};transform:rotate(-14deg);flex:none">
<g stroke="#111" stroke-width="12" stroke-linejoin="round" fill="currentColor">
<path d="M100 20C140 20 160 34 160 54C160 74 140 84 100 84C60 84 40 74 40 54C40 34 60 20 100 20Z"/>
<path d="M100 74C136 74 154 88 154 108C154 128 136 138 100 138C64 138 46 128 46 108C46 88 64 74 100 74Z"/>
<path d="M100 128C130 128 146 141 146 159C146 177 130 186 100 186C70 186 54 177 54 159C54 141 70 128 100 128Z"/>
<path d="M100 176C124 176 136 188 136 203C136 219 124 230 100 244C76 230 64 219 64 203C64 188 76 176 100 176Z"/></g></svg>"""


# ---------------------------------------------------------------- textura de fundo
# Curvas do guizo bem grandes e discretas no fundo escuro. São 8 composições diferentes que se alternam
# (com giro e posição variando), então um post não fica igual ao do lado e o padrão só repete depois de um tempo.
SEG = ["M100 20C140 20 160 34 160 54C160 74 140 84 100 84C60 84 40 74 40 54C40 34 60 20 100 20Z",
       "M100 74C136 74 154 88 154 108C154 128 136 138 100 138C64 138 46 128 46 108C46 88 64 74 100 74Z",
       "M100 128C130 128 146 141 146 159C146 177 130 186 100 186C70 186 54 177 54 159C54 141 70 128 100 128Z",
       "M100 176C124 176 136 188 136 203C136 219 124 230 100 244C76 230 64 219 64 203C64 188 76 176 100 176Z"]
ARCS = ["M178 30C196 50 196 80 178 100", "M196 14C224 46 224 96 196 128",
        "M22 30C4 50 4 80 22 100", "M4 14C-24 46 -24 96 4 128"]
_VAR = {"n": None}


def set_variant(n):
    """main.py chama com o número do post, para a textura ir mudando em sequência."""
    _VAR["n"] = n


def _seed(key):
    if _VAR["n"] is not None:
        return _VAR["n"]
    return sum(ord(ch) * (i + 1) for i, ch in enumerate(str(key))) % 997


def _rattle(x, y, size, rot, stroke, op, sw=3, fill="none", arcs=False):
    sc = size / 260
    paths = "".join(f'<path d="{d}"/>' for d in SEG)
    a = "".join(f'<path d="{d}"/>' for d in ARCS) if arcs else ""
    return (f'<g transform="translate({x} {y}) rotate({rot}) scale({sc:.3f}) translate(-100 -130)" '
            f'stroke="{stroke}" stroke-opacity="{op}" fill="{fill}" stroke-width="{sw / sc:.1f}" '
            f'stroke-linecap="round" stroke-linejoin="round">{paths}{a}</g>')


def texture(key="", w=1080, h=1350, tone="dark"):
    n = _seed(key)
    # stories (1920) usam as 8 composições; no feed só as que não brigam com o texto
    v = [0, 1, 2, 3, 5, 6, 7][n % 7] if h >= 1900 else [1, 2, 3, 5, 7, 0][n % 6]  # faixa diagonal (4) cruzava o texto do story
    j = (n // 8) % 5 - 2  # pequeno giro extra, muda a cada volta completa
    dark = tone == "dark"
    line = Y if dark else K
    g = ""
    if v == 0:    # guizo amarelo sólido gigante, cortado no canto
        g = _rattle(w * 1.06, h * 1.02, h * .5, -18 + j * 3, K, 1, 10, fill=Y)
    elif v == 1:  # anéis grossos saindo do canto de baixo
        for i in range(6):
            r = 180 + i * 150
            g += (f'<ellipse cx="{w * .95}" cy="{h * 1.02}" rx="{r * 1.5}" ry="{r}" fill="none" stroke="{line}" '
                  f'stroke-opacity="{.30 - i * .04:.2f}" stroke-width="{12 - i}" transform="rotate({-12 + j * 3} {w * .95} {h * 1.02})"/>')
    elif v == 2:  # contorno gigante e grosso pela direita
        g = _rattle(w * .9, h * .72, h * .95, -14 + j * 3, line, .22, 9)
    elif v == 3:  # padrão diagonal de guizos pequenos
        for yy in range(-1, int(h / 230) + 2):
            for xx in range(-1, int(w / 230) + 2):
                g += _rattle(xx * 230 + (115 if yy % 2 else 0), yy * 230, 120, -14 + j * 4, line, .09, 3)
    elif v == 4:  # faixa amarela diagonal com guizos recortados
        g = (f'<g transform="rotate({-16 + j * 2} {w / 2} {h * .78 + 75})"><rect x="{-w}" y="{h * .78}" width="{w * 3}" height="150" fill="{Y}"/>'
             + "".join(_rattle(-200 + i * 150, h * .78 + 75, 100, 90, K, .9, 6) for i in range(int(w * 2.4 / 150))) + '</g>')
    elif v == 5:  # guizo tom sobre tom com as ondas de vibração em amarelo
        g = (_rattle(w * .9, h * .9, h * .48, -20 + j * 2, "#2a2a2a" if dark else "#d9d4c8", 1, 8, fill="#1b1b1b" if dark else "#ebe6da")
             + f'<g transform="translate({w * .9} {h * .9}) rotate({-20 + j * 2}) scale({h * .48 / 260:.3f}) translate(-100 -130)" fill="none" '
             f'stroke="{Y}" stroke-width="{8 / (h * .48 / 260):.1f}" stroke-linecap="round">' + "".join(f'<path d="{d}"/>' for d in ARCS) + '</g>')
    elif v == 6:  # ondas amarelas empilhadas no pé
        for i in range(4):
            yy = h - 14 - i * 34
            g += (f'<path d="M-20 {yy} Q {w * .25} {yy - 40} {w * .5} {yy} T {w + 20} {yy}" fill="none" stroke="{Y}" '
                  f'stroke-opacity="{.9 - i * .2:.2f}" stroke-width="{12 - i * 2.5}" stroke-linecap="round"/>')
    else:         # guizo deitado atravessando o fundo, contorno grosso
        g = _rattle(w * .5, h * .9, w * 1.25, 76 + j * 2, line, .2, 9)
    return (f'<svg class="abs" style="left:0;top:0;pointer-events:none" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}">{g}</svg>')

def _font() -> Path:
    f = FONTS / "Montserrat.ttf"
    if not f.exists():
        FONTS.mkdir(parents=True, exist_ok=True)
        f.write_bytes(requests.get(FONT_URL, timeout=60).content)
    return f


BRAND = ROOT / "assets" / "brand"


def asset(name):
    f = BRAND / name
    return f if f.exists() else None


def mascot(name, width, style=""):
    """Cobrinha do guizo (poses em assets/brand). Sem a imagem, não desenha nada."""
    f = asset(f"{name}.png") or asset("mascote.png")
    return (f'<img src="{f.as_uri()}" style="width:{width}px;display:block;'
            f'filter:drop-shadow(0 14px 22px rgba(0,0,0,.35));{style}">') if f else ""


def guizo(w=40, c=Y):
    return GUIZO.format(w=w, h=int(w * 1.3), c=c)


def seal(dark=True, size=40):
    selo = asset("selo.png")
    if dark and selo:
        return f'<img src="{selo.as_uri()}" style="height:{int(size * 1.9)}px;display:block">'
    bg, fg, ic = (K, "#fff", Y) if dark else (Y, K, K)
    return (f'<div class="seal" style="background:{bg}">{guizo(size, ic)}'
            f'<span style="color:{fg};font-size:{int(size * 1.02)}px">guizo</span></div>')


def _junta(t: str) -> str:
    """Valor não quebra em duas linhas: 'R$ 30 milhões', '22 h', '5 mil' andam juntos (nota do revisor em 23/12)."""
    t = re.sub(r"R\$ (?=\d)", "R$\u00a0", t or "")
    return re.sub(r"(\d) (?=(?:milhões|milhão|bilhões|mil|reais|anos|dias|horas|h|km|graus)\b)", "\\1\u00a0", t)


def mark(t: str, color=Y, bg=None) -> str:
    t = _junta(t)
    style = f"color:{color}" + (f";background:{bg};padding:0 12px;-webkit-box-decoration-break:clone;box-decoration-break:clone" if bg else "")
    return re.sub(r"\*(.+?)\*", rf'<span style="{style}">\1</span>', html.escape(t or ""))


def plain(t: str) -> str:
    return (t or "").replace("*", "")


def fs(t: str, steps) -> int:
    n = len(plain(t))
    for lim, size in steps:
        if n <= lim:
            return size
    return steps[-1][1]


def esc(t):
    return html.escape(t or "")


def css(w, h):
    return f"""@font-face{{font-family:G;src:url("{_font().as_uri()}");font-weight:100 900}}
*{{margin:0;padding:0;box-sizing:border-box}}
html,body{{width:{w}px;height:{h}px;overflow:hidden;font-family:G;color:#fff;background:{K}}}
.seal{{display:inline-flex;align-items:center;gap:10px;padding:12px 26px 12px 18px;border-radius:60px}}
.seal span{{font-weight:900;letter-spacing:-2px;line-height:1}}
h1{{font-weight:900;letter-spacing:-3px;line-height:.98}}
.tag{{display:inline-block;font-weight:800;font-size:28px;letter-spacing:4px;padding:11px 22px;border-radius:10px}}
.abs{{position:absolute}}
.handle{{position:absolute;left:56px;bottom:48px;font-weight:700;font-size:24px;opacity:.8}}
.swipe{{position:absolute;right:56px;bottom:46px;font-weight:800;font-size:26px;letter-spacing:3px}}
.credit{{position:absolute;right:18px;font-weight:500;font-size:11px;letter-spacing:.5px;color:rgba(255,255,255,.42);text-shadow:0 1px 2px rgba(0,0,0,.7)}}
.zebra{{position:absolute;left:0;right:0;height:110px;background:repeating-linear-gradient(-45deg,{Y} 0 40px,{K} 40px 80px)}}
.box{{background:#1c1c1c;border-left:10px solid {Y};border-radius:16px;padding:30px 36px}}
.lbl{{font-weight:800;font-size:26px;letter-spacing:3px;color:{Y}}}
.val{{font-weight:600;font-size:38px;margin-top:6px;line-height:1.25}}
.big{{font-weight:900;font-size:84px;line-height:1;margin-top:4px}}
"""


FIT = '''<script>document.fonts.ready.then(()=>{document.querySelectorAll('[data-fit]').forEach(el=>{
const [m,ref]=el.dataset.fit.split('|');const top=q=>{const o=document.querySelector(q);return o?o.getBoundingClientRect().top-18:1e9};
const bot=q=>{const o=document.querySelector(q);return o?o.getBoundingClientRect().bottom+18:0};
const ok=()=>{const r=el.getBoundingClientRect();return m==='max'?r.bottom<=+ref:m==='min'?r.top>=Math.max(+ref||0,bot('#foto')):r.bottom<=top(ref)};
for(let k=0;k<30&&!ok();k++){const ns=[el,...el.querySelectorAll('*')];const f=ns.map(n=>parseFloat(getComputedStyle(n).fontSize));
ns.forEach((n,i)=>n.style.fontSize=(f[i]*0.95)+'px')}})});</script>'''


def page(body, w=1080, h=1350):
    # textos longos encolhem sozinhos até caber (data-fit="max|Y", "min|Y" ou "above|#id")
    return f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{css(w, h)}</style></head><body>{body}{FIT}</body></html>"


# ---------------------------------------------------------------- feed
# Sistema de categorias (v1): toda capa traz a etiqueta da categoria no MESMO lugar (em cima do título),
# sempre com a mesma cor. Quem olha a grade acha rápido o tipo de post que procura.
CATS = {
    "NOVIDADE": (Y, K, ""),
    "BOMBOU": ("#fff", K, ""),
    "POLICIA": (R, "#fff", ""),
    "ALERTA": (R, "#fff", ""),
    "CIDADE": ("transparent", Y, f"border:3px solid {Y};"),
    "EVENTO": ("transparent", "#fff", "border:3px solid #fff;"),
}
NOMES = {"POLICIA": "POLÍCIA"}


def cat_tag(d, size=28, light=False):
    tipo = (d.get("tipo") or "NOVIDADE").upper().replace("Í", "I")
    bg, fg, extra = CATS.get(tipo, CATS["NOVIDADE"])
    if light and (bg in ("transparent", "#fff", Y)):  # fundo claro: etiqueta preta para não sumir
        bg, fg, extra = K, (Y if fg in (Y, K) else "#fff"), ""
    urg = d.get("urgente")
    pre = (f'<span class="tag" style="background:{R};color:#fff;font-size:{size}px;margin-right:12px">'
           f'{"ATUALIZAÇÃO" if urg == "atualizacao" else "URGENTE"}</span>') if urg else ""
    return pre + (f'<span class="tag" style="background:{bg};color:{fg};font-size:{size}px;{extra}">'
                  f'{NOMES.get(tipo, tipo)}</span>')


def cover_pedido(d, img, credit="", swipe=False, h=1350):
    """Quadro "Pediram no direct": foto de ponta a ponta, a mensagem do leitor num comprimido pequeno e a manchete.
    Sem nome nem foto da pessoa, a não ser que o Rafael mande ("pedido_foto")."""
    foto = (f'<img src="{esc(d["pedido_foto"])}" style="width:52px;height:52px;border-radius:50%;object-fit:cover">' if d.get("pedido_foto")
            else f'<div style="width:52px;height:52px;border-radius:50%;background:{K};display:flex;align-items:center;justify-content:center">{guizo(30)}</div>')
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>
      <img class="abs" src="{esc(img)}" style="left:0;top:0;width:1080px;height:{h}px;object-fit:cover;object-position:{esc(d.get("foco") or "50% 30%")}">
      <div class="abs" style="left:0;right:0;top:0;height:240px;background:linear-gradient(180deg,rgba(0,0,0,.7),rgba(0,0,0,0))"></div>
      <div class="abs" style="left:0;right:0;top:{h - 790}px;bottom:0;background:linear-gradient(180deg,rgba(17,17,17,0) 0%,rgba(17,17,17,.82) 34%,{K} 62%)"></div>
      <div class="abs" style="left:56px;top:50px">{seal()}</div>
      {f'''<div class="abs" style="right:44px;top:56px;background:{Y};color:{K};border-radius:40px;padding:12px 26px;font-weight:900;font-size:28px;letter-spacing:2px">{esc(d["selo"].upper())}</div>''' if d.get("selo") else ""}
      <div class="abs" style="left:56px;right:56px;bottom:120px">
        <div style="display:flex;justify-content:center;margin-bottom:44px"><div style="display:inline-flex;align-items:center;gap:12px;background:rgba(255,255,255,.95);border-radius:60px;padding:8px 24px 8px 8px;box-shadow:0 12px 34px rgba(0,0,0,.5);max-width:860px">
          {foto}<div style="color:#111;font-weight:800;font-size:26px;line-height:1.2">{esc(d["pedido"][:90])}</div></div></div>
        <div style="font-weight:800;font-size:40px;color:#ddd">Pediram, a gente foi atrás 👇</div>
        <h1 style="font-size:{fs(d["titulo"], [(28, 112), (44, 96), (999, 78)])}px;letter-spacing:-4px;margin-top:10px">{mark(d["titulo"])}</h1>
        {f'''<div style="font-weight:700;font-size:36px;line-height:1.25;color:#cfcfcf;margin-top:20px">{esc(d["subtitulo"])}</div>''' if d.get("subtitulo") else ""}
      </div>
      <div class="handle">{HANDLE}</div>{f'''<div class="swipe" style="color:{Y}">ARRASTA →</div>''' if swipe else ""}
      {f'''<div class="credit" style="bottom:20px">{esc(credit)}</div>''' if credit else ""}''', h=h)


FAIXAS = [  # (o que o título diz, palavra da faixa). A do cancelamento do Livinho (28/12) foi a capa que mais rendeu seguidor por pessoa
    (r"\bcancelad([oa])s?\b", lambda m: "CANCELAD" + m.group(1).upper()),
    (r"\badiad([oa])s?\b", lambda m: "ADIAD" + m.group(1).upper()),
    (r"\b(?:sem|falta(?:r|rá)?(?: de)?|ficam? sem|corte de|corta a) [aá]gua\b|desabastecimento", lambda m: "SEM ÁGUA"),
    (r"\b(?:sem|falta(?:r|rá)?(?: de)?|ficam? sem|queda de|corte de) (?:luz|energia)\b|apag[aã]o", lambda m: "SEM LUZ"),
    (r"\binterditad([oa])s?\b", lambda m: "INTERDITAD" + m.group(1).upper()),
    (r"\bbloquead([oa])s?\b", lambda m: "BLOQUEAD" + m.group(1).upper()),
    (r"\bgolpes?\b", lambda m: "GOLPE"),
    (r"\b[uú]ltimo dia\b|\b(?:acaba|termina) hoje\b", lambda m: "ÚLTIMO DIA"),
    (r"\b(?:temporal|granizo|vendaval)\b", lambda m: "TEMPORAL"),
]
SEM_FAIXA = re.compile(r"\bn[aã]o (?:foi|fica|deve|ser[aá]|vai|est[aá]|tem)\b|volt(?:a|ou|am)\b|normaliz|liberad|desconto|risco de|chance|pode ter|contra (?:o )?golpe", re.I)


def palavra_faixa(titulo: str) -> str:
    """A palavra da faixa atravessada na capa de aviso ('' = sem faixa). Só quando o título afirma o fato."""
    t = plain(titulo)
    if SEM_FAIXA.search(t):
        return ""
    return next((f(m) for r, f in FAIXAS if (m := re.search(r, t, re.I))), "")


def titulo_sem_palavra(titulo: str, palavra: str) -> str:
    """O título sem o que a palavra gigante já diz ("Sem água no Presidente" com SEM ÁGUA vira "No Presidente").
    Devolve '' quando não dá para tirar sem estragar a frase: aí a capa fica só com o título, sem palavra repetida."""
    t = re.sub(r"\s+", " ", plain(titulo)).strip()
    if palavra in ("SEM ÁGUA", "SEM LUZ"):
        fato = r"(?:sem|falta(?: de)?) (?:[aá]gua|luz|energia)"
        t2 = re.sub(rf"^{fato}\b[:,]? *", "", t, flags=re.I)
        if t2 == t:  # "Presidente fica sem água nesta quarta" vira "Presidente, nesta quarta"
            t2 = re.sub(rf"^(.{{4,}}?) (?:t[aá]|est[aá]|estão|fica(?:m|rá|rão)?|v(?:ai|ão) ficar|segue(?:m)?) {fato}\b[:,]? *(?=\S)", r"\1, ", t, flags=re.I)
        if t2 == t:  # "Onze bairros sem luz depois do temporal" vira "Onze bairros, depois do temporal"
            t2 = re.sub(rf"^(.{{4,}}?),? (?:(?:t[aá]|est[aá]|estão|fica(?:m|rá|rão)?) )?{fato}\b[:,]? *(.*)$", lambda m: m.group(1) + (", " + m.group(2) if m.group(2) else ""), t, flags=re.I)
    elif re.match(r"(INTERDITAD|BLOQUEAD)", palavra):
        fato = re.escape(palavra[:-1]) + r"[oa]s?"
        t2 = re.sub(rf" *(?:(?:t[aá]|est[aá]|estão|foi|fica|será|segue) )?\b{fato}\b", "", t, flags=re.I)
    else:
        t2 = re.sub(rf"^{re.escape(palavra)}\b[:,]? *", "", t, flags=re.I)
    if t2 == t:
        raiz = palavra.replace("SEM ", "").rstrip("SOA")
        return "" if re.search(rf"\b{re.escape(raiz)}", t, re.I) else t
    t2 = t2.strip(" ,:")
    return t2[0].upper() + t2[1:] if len(t2) >= 6 and " " in t2 else ""


def _tam_palavra(p: str, largura=960, teto=220) -> int:
    """Maior tamanho de letra em que a palavra gigante cabe numa linha só (largura média das letras na Montserrat Black)."""
    soma = sum(.36 if c in "IÍ " else .92 if c in "MW" else .82 if c in "OÓGQDAÁUÚN" else .7 for c in p)
    return min(teto, int(largura / max(soma, 1)))


def cover_aviso(d, img, credit="", swipe=False):
    """Aviso urgente: foto limpa em cima, a palavra do fato gigante em amarelo e o onde/quando logo embaixo.
    Até 30/12 a palavra ia numa faixa atravessada, que tapava a foto e repetia o título (o revisor deu nota 5).
    A faixa ficou só para evento cancelado ou adiado, onde riscar a foto faz sentido."""
    palavra = d["faixa"]
    if re.match(r"(CANCELAD|ADIAD)", palavra):
        return _aviso_faixa(d, img, credit, swipe)
    t = titulo_sem_palavra(d["titulo"], palavra)
    lugar = re.split(r",| - | – | \(", str(d.get("onde") or ""))[0].strip()
    if not t and len(lugar) >= 5 and lugar.lower() != "cascavel":  # "Bairros sem água": a palavra em cima e os bairros como título
        t = lugar
    if not t:
        palavra, t = "", d["titulo"]
    onde = re.split(r",| - | – | \(", str(d.get("onde") or ""))[0].strip()
    if onde and re.sub(r"^bairro ", "", plain(onde).lower()) in plain(t).lower():
        onde = ""
    quando = str(d.get("quando") or "").strip()
    if quando and plain(quando).lower() in plain(t).lower():
        quando = ""
    info = " &nbsp; ".join(x for x in (f"📍 {esc(onde)}" if onde else "", f"🗓 {esc(quando)}" if quando else "") if x)
    sub = d.get("subtitulo") or ""
    selo = str(d.get("selo") or "").upper()[:18]
    if not selo or selo == d["faixa"] or selo in ("ALERTA", "AVISO"):
        selo = "URGENTE"
    tam_p = _tam_palavra(palavra) if palavra else 0
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>
      <img class="abs" src="{esc(img)}" style="left:0;top:0;width:1080px;height:800px;object-fit:cover;object-position:{esc(d.get("foco") or "50% 40%")};filter:brightness(1.06) saturate(1.15) contrast(1.06)">
      <div class="abs" style="left:0;right:0;top:0;height:190px;background:linear-gradient(180deg,rgba(0,0,0,.5),rgba(0,0,0,0))"></div>
      <div class="abs" style="left:0;right:0;top:520px;height:290px;background:linear-gradient(180deg,rgba(17,17,17,0),rgba(17,17,17,.75) 62%,{K})"></div>
      <div class="abs" style="left:56px;top:52px">{seal()}</div>
      <div class="abs" style="right:{150 if swipe else 44}px;top:56px;background:{R};color:#fff;border-radius:40px;padding:12px 26px;font-weight:900;font-size:26px;letter-spacing:2px">{esc(selo)}</div>
      <div class="abs" data-fit="min|640" style="left:56px;right:56px;bottom:130px">
        {f'<div style="font-weight:900;font-size:{tam_p}px;letter-spacing:-5px;line-height:.95;color:{Y};white-space:nowrap">{esc(palavra)}</div>' if palavra else ''}
        <h1 style="font-size:{fs(t, [(20, 100), (34, 88), (54, 74), (999, 64)]) if palavra else fs(t, [(26, 128), (38, 112), (54, 96), (999, 82)])}px;letter-spacing:-2px;line-height:1.04;margin-top:{14 if palavra else 0}px">{mark(t)}</h1>
        {f'<div style="font-weight:700;font-size:36px;line-height:1.3;color:#e8e8e8;margin-top:20px">{esc(sub)}</div>' if sub and len(sub) <= 95 else ''}
        {f'<div style="font-weight:800;font-size:36px;line-height:1.35;color:{Y};margin-top:18px">{info}</div>' if info else ''}
      </div>
      {f'<div class="credit" style="bottom:20px">{esc(credit)}</div>' if credit else ''}
      <div class="handle">{HANDLE}</div>{'<div class="swipe" style="color:' + Y + '">ARRASTA →</div>' if swipe else ''}''')


def _aviso_faixa(d, img, credit="", swipe=False):
    """Evento cancelado ou adiado: foto escurecida de ponta a ponta, faixa amarela atravessada e o fato em letra grande.
    A palavra da faixa diz o que houve; o título diz onde, desde quando ou até quando."""
    t = d["titulo"]
    # a faixa já grita "SEM ÁGUA": o título não repete ("Sem água no Presidente" vira "No Presidente")
    m = re.match(r"\**(?:sem|falta de) (?:[aá]gua|luz|energia)\** +((?:n[oa]s?|em) .{4,})$", t, re.I) if str(d["faixa"]).startswith("SEM ") else None
    if m:
        t = m.group(1)[0].upper() + m.group(1)[1:]
    selo = str(d.get("selo") or "AGORA").upper()[:18]
    if selo == d["faixa"]:
        selo = "URGENTE"
    onde = str(d.get("onde") or "").strip()
    if onde and plain(onde).lower().replace("bairro ", "") in plain(t).lower():
        onde = ""
    info = "<br>".join(x for x in (f"📍 {esc(onde)}" if onde else "", f"🗓 {esc(d['quando'])}" if d.get("quando") else "") if x)
    sub = d.get("subtitulo") or ""
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>
      <img class="abs" src="{esc(img)}" style="left:0;top:0;width:1080px;height:760px;object-fit:cover;object-position:{esc(d.get("foco") or "50% 40%")};filter:saturate(.8) contrast(1.1)">
      <div class="abs" style="left:0;right:0;top:0;height:230px;background:linear-gradient(180deg,rgba(0,0,0,.65),rgba(0,0,0,0))"></div>
      <div class="abs" style="left:0;right:0;top:460px;height:310px;background:linear-gradient(180deg,rgba(17,17,17,0),rgba(17,17,17,.85) 60%,{K})"></div>
      <div class="abs" style="left:56px;top:52px">{seal()}</div>
      <div class="abs" style="right:{150 if swipe else 44}px;top:56px;background:{K};color:{Y};border-radius:40px;padding:12px 26px;font-weight:900;font-size:26px;letter-spacing:2px">{esc(selo)}</div>
      {faixa_aviso(d["faixa"])}
      <div class="abs" data-fit="min|560" style="left:56px;right:56px;bottom:{150 if not info else 130}px">
        <h1 style="font-size:{fs(t, [(26, 132), (38, 116), (54, 98), (999, 82)])}px;letter-spacing:-3px;line-height:1">{mark(t)}</h1>
        {f'<div style="font-weight:700;font-size:36px;line-height:1.3;color:#e8e8e8;margin-top:22px">{esc(sub)}</div>' if sub and len(sub) <= 95 else ''}
        {f'<div style="font-weight:800;font-size:36px;line-height:1.35;color:{Y};margin-top:18px">{info}</div>' if info else ''}
      </div>
      {f'<div class="credit" style="bottom:20px">{esc(credit)}</div>' if credit else ''}
      <div class="handle">{HANDLE}</div>{'<div class="swipe" style="color:' + Y + '">ARRASTA →</div>' if swipe else ''}''')


def faixa_aviso(palavra: str) -> str:
    tam, esp = (86, 14) if len(palavra) <= 10 else (76, 9)
    return (f'<div class="abs" style="left:-80px;top:560px;width:1260px;transform:rotate(-6deg);background:{Y};color:{K};text-align:center;'
            f'font-weight:900;font-size:{tam}px;letter-spacing:{esp}px;padding:18px 0;box-shadow:0 14px 40px rgba(0,0,0,.5)">{esc(palavra)}</div>')


def cover_photo(d, img, credit="", swipe=False, h=1350):
    if d.get("faixa") and h == 1350:
        return cover_aviso(d, img, credit, swipe)
    if d.get("pedido") and h == 1350:
        return cover_pedido(d, img, credit, swipe, h)
    return _cover_photo(d, img, credit, swipe, h)


def _cover_photo(d, img, credit="", swipe=False, h=1350):
    """Capa com foto. 3 enquadramentos (o robô escolhe pelo formato da imagem):
    cheia  = foto vertical/quadrada ocupando a capa toda (padrão das páginas grandes);
    split  = foto deitada: faixa de foto de ponta a ponta em cima, título no preto embaixo (sem caixinha);
    contida = cartaz/arte do evento (tem texto): inteira e grande, sem cortar, sobre ela mesma desfocada."""
    t = d["titulo"]
    # local e data em linhas separadas, e na capa só o nome do lugar (o endereço completo fica no slide 2 e na legenda):
    # endereço comprido em amarelo foi o defeito mais repetido nas revisões de dezembro
    onde = re.split(r",| - | – | \(", str(d.get("onde") or ""))[0].strip()
    linhas = [f"📍 {esc(onde)}" if onde else "", f"🗓 {esc(d.get('quando'))}" if d.get("quando") else ""]
    info = "<br>".join(x for x in linhas if x)
    selo = str(d.get("selo") or "").upper()
    # no carrossel o Instagram põe o contador "1/3" no canto direito: o selo fica ao lado dele, não embaixo
    pilula = lambda topo, f=Y, c=K: (f'<div class="abs" style="right:{150 if swipe else 44}px;top:{topo}px;background:{f};color:{c};border-radius:40px;padding:12px 26px;'
                                     f'font-weight:900;font-size:26px;letter-spacing:2px">{esc(selo)}</div>') if selo else ""
    st = h != 1350
    lay = d.get("foto_layout") or ("contida" if d.get("foto_contida") else "cheia")
    foco = esc(d.get("foco") or "50% 40%")
    if d.get("chamada") and lay == "cheia":  # palavra gigante (HOJE): foto no alto, chamada e título no preto, sem tapar o assunto
        lay, foco = "split", esc(d.get("foco_chamada") or "50% 18%")
    if lay == "arte":  # cartaz do parceiro já no formato do feed: vai como ele fez, só com o selo do guizo (repost limpo)
        return page(f'''<img class="abs" src="{esc(img)}" style="inset:0;width:100%;height:100%;object-fit:cover">
      <div class="abs" style="left:40px;top:40px">{seal()}</div>
      {f'<div class="credit" style="bottom:20px">{esc(credit)}</div>' if credit else ''}
      {'<div class="swipe" style="color:#fff;text-shadow:0 2px 8px rgba(0,0,0,.7)">ARRASTA →</div>' if swipe else ''}''', h=h)
    var = d.get("variante") if (lay == "cheia" and not st and not d.get("chamada")) else None
    info_html = f'<div style="font-weight:700;font-size:34px;line-height:1.35;color:{Y};margin-top:18px">{info}</div>' if info else ''
    sub_ok = d.get("subtitulo") and len(plain(t)) <= 34
    if var == "topo":  # texto EM CIMA, foto ocupando a parte de baixo (grade não fica repetida)
        return page(f'''<div class="abs" style="inset:0;background:#0b0b0b"></div>
      <img class="abs" src="{esc(img)}" style="left:0;top:250px;width:1080px;height:1100px;object-fit:cover;object-position:{foco};filter:brightness(1.06) saturate(1.15) contrast(1.04)">
      <div class="abs" style="left:0;right:0;top:250px;height:560px;background:linear-gradient(180deg,#0b0b0b,rgba(11,11,11,.82) 45%,rgba(11,11,11,0))"></div>
      <div class="abs" style="left:0;right:0;bottom:0;height:200px;background:linear-gradient(180deg,rgba(0,0,0,0),rgba(0,0,0,.55))"></div>
      <div class="abs" style="left:56px;top:52px">{seal()}</div>
      {pilula(56)}
      <div class="abs" data-fit="max|720" style="left:56px;right:56px;top:170px">
        {cat_tag(d)}
        <h1 style="font-size:{fs(t, [(24, 128), (34, 114), (52, 98), (999, 84)])}px;margin-top:22px">{mark(t)}</h1>
        {f'<div style="font-weight:600;font-size:32px;color:rgba(255,255,255,.9);margin-top:18px;line-height:1.3">{esc(d.get("subtitulo", ""))}</div>' if sub_ok else ''}
        {info_html}
      </div>
      {f'<div class="credit" style="bottom:20px">{esc(credit)}</div>' if credit else ''}
      <div class="handle">{HANDLE}</div>{'<div class="swipe" style="color:' + Y + '">ARRASTA →</div>' if swipe else ''}''', h=h)
    if var == "faixa":  # bloco amarelo com o título em preto em cima, foto de ponta a ponta embaixo
        return page(f'''<div class="abs" style="inset:0;background:{Y}"></div>
      <img class="abs" src="{esc(img)}" style="left:0;top:520px;width:1080px;height:830px;object-fit:cover;object-position:{foco.split()[0]} 38%;filter:saturate(1.12) contrast(1.04)">
      <div class="abs" style="left:0;right:0;top:1130px;height:220px;background:linear-gradient(180deg,rgba(0,0,0,0),rgba(0,0,0,.6))"></div>
      <svg class="abs" style="left:0;top:500px;filter:drop-shadow(0 18px 22px rgba(0,0,0,.35))" width="1080" height="170" viewBox="0 0 1080 170">
        <path d="M0 0 H1080 V96 C 930 136, 760 76, 560 104 C 380 130, 210 140, 0 112 Z" fill="{Y}"/>
        <path d="M-10 124 C 200 152, 380 142, 560 116 C 760 86, 930 148, 1090 104" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="6" stroke-linecap="round"/>
      </svg>
      <div class="abs" style="left:56px;top:52px">{seal()}</div>
      {pilula(56, K, Y)}
      <div class="abs" data-fit="max|560" style="left:56px;right:56px;top:150px;min-height:390px;display:flex;flex-direction:column;align-items:flex-start;justify-content:center;color:{K}">
        <span class="tag" style="background:{K};color:{Y};font-size:24px">{esc(NOMES.get(d.get("tipo", ""), d.get("tipo", "")))}</span>
        <h1 style="font-size:{fs(t, [(24, 112), (34, 96), (52, 82), (999, 70)])}px;margin-top:20px;line-height:1.17;color:{K}">{mark(t, Y, K)}</h1>
        {f'<div style="font-weight:800;font-size:32px;line-height:1.35;color:{K};margin-top:16px">{info}</div>' if info else ''}
      </div>
      {f'<div class="credit" style="bottom:20px">{esc(credit)}</div>' if credit else ''}
      <div class="handle">{HANDLE}</div>{'<div class="swipe" style="color:#fff">ARRASTA →</div>' if swipe else ''}''', h=h)
    if lay == "contida":
        fundo = (f'<img class="abs" src="{esc(img)}" style="inset:-60px;width:calc(100% + 120px);height:calc(100% + 120px);object-fit:cover;filter:blur(38px) brightness(.5) saturate(1.2)">'
                 f'<img id="foto" class="abs" src="{esc(img)}" style="left:50%;top:{110 if not st else 250}px;transform:translateX(-50%);max-width:1000px;max-height:{700 if not st else 980}px;'
                 f'width:auto;height:auto;border-radius:22px;box-shadow:0 30px 80px rgba(0,0,0,.6)">')
        grad = "linear-gradient(180deg,rgba(0,0,0,.35) 0,rgba(0,0,0,0) 20%,rgba(0,0,0,0) 50%,rgba(0,0,0,.8) 75%,#000 100%)"
    elif lay == "split":
        fh = (960 if not st else 1180) if not d.get("chamada") else (610 if not st else 900)  # com chamada, sobra espaço pro texto grande
        fundo = (f'<div class="abs" style="inset:0;background:#0b0b0b"></div>'
                 f'<img class="abs" src="{esc(img)}" style="left:0;top:{0 if not st else 200}px;width:1080px;height:{fh}px;object-fit:cover;object-position:{foco}">')
        grad = (f"linear-gradient(180deg,rgba(0,0,0,.45) 0,rgba(0,0,0,0) {14 if not st else 18}%,rgba(0,0,0,0) {40 if not st else 45}%,"
                f"rgba(11,11,11,.86) {60 if not st else 64}%,#0b0b0b {71 if not st else 71}%,#0b0b0b 100%)")
        if d.get("chamada"):  # foto mais baixa: o degradê termina onde a foto acaba (sem corte seco)
            fim = round(fh / h * 100) + (0 if not st else round(200 / h * 100))
            grad = (f"linear-gradient(180deg,rgba(0,0,0,.45) 0,rgba(0,0,0,0) 14%,rgba(0,0,0,0) {fim - 16}%,"
                    f"#0b0b0b {fim - 1}%,#0b0b0b 100%)")
    else:
        fundo = f'<img class="abs" src="{esc(img)}" style="inset:0;width:100%;height:100%;object-fit:cover;object-position:{foco};filter:brightness(1.06) saturate(1.15) contrast(1.04)">'
        grad = "linear-gradient(180deg,rgba(0,0,0,.45) 0,rgba(0,0,0,0) 18%,rgba(0,0,0,0) 52%,rgba(0,0,0,.7) 76%,rgba(0,0,0,.92) 100%)"
    return page(f'''{fundo}
      <div class="abs" style="inset:0;background:{grad}"></div>
      <div class="abs" style="left:56px;top:{52 if not st else 200}px">{seal()}</div>
      {pilula(56 if not st else 204)}
      <div class="abs" data-fit="min|{140 if not st else 300}" style="left:56px;right:56px;bottom:{150 if not st else 380}px">
        {f'<div style="font-weight:900;font-size:{205 if len(d.get("chamada", "")) <= 5 else 150}px;line-height:.86;letter-spacing:-8px;color:{Y};text-shadow:0 10px 50px rgba(0,0,0,.55);margin:0 0 26px -8px">{esc(d.get("chamada", "").upper())}</div>' if d.get("chamada") else ''}
        {cat_tag(d)}
        <h1 style="font-size:{fs(t, [(24, 132), (34, 116), (52, 98), (999, 82)]) if lay != "cheia" or d.get("chamada") else fs(t, [(24, 112), (34, 100), (52, 88), (999, 76)])}px;margin-top:22px;text-shadow:0 4px 30px rgba(0,0,0,.55)">{mark(t)}</h1>
        {f'<div style="font-weight:600;font-size:34px;color:rgba(255,255,255,.9);margin-top:22px;line-height:1.3">{esc(d.get("subtitulo", ""))}</div>' if d.get("subtitulo") and len(plain(t)) <= 34 else ''}
        {f'<div style="font-weight:700;font-size:34px;line-height:1.35;color:{Y};margin-top:18px">{info}</div>' if info else ''}
      </div>
      {f'<div class="credit" style="bottom:{20 if not st else 250}px">{esc(credit)}</div>' if credit else ''}
      <div class="handle">{HANDLE}</div>{'<div class="swipe" style="color:' + Y + '">ARRASTA →</div>' if swipe else ''}''', h=h)


def cover_alert(d, swipe=False, h=1350):
    """Capa de alerta (radar, trânsito, obra, falta de água/luz): faixa zebrada e quadro de informações."""
    t = d["titulo"]
    rows = ""
    if d.get("onde"):
        rows += f'<div class="lbl">📍 ONDE</div><div class="val" style="margin-bottom:22px">{esc(d["onde"])}</div>'
    dados = [x for x in d.get("dados", []) if x.get("valor")][:2]
    if dados:
        rows += '<div style="display:flex;gap:60px">' + "".join(
            f'<div><div class="lbl">{esc(x["rotulo"]).upper()}</div><div class="big">{esc(x["valor"])}</div></div>' for x in dados) + "</div>"
    elif d.get("quando"):
        rows += f'<div class="lbl">🗓 QUANDO</div><div class="val">{esc(d["quando"])}</div>'
    top = 0 if h == 1350 else 120
    return page(f'''{texture(t, 1080, h)}<div class="zebra" style="top:{top}px"></div>
      <div class="abs" style="left:56px;top:{top + 170}px">{cat_tag(d)}</div>
      <h1 class="abs" data-fit="above|#box" style="left:56px;right:56px;top:{top + 270}px;font-size:{fs(t, [(26, 140), (44, 118), (999, 96)])}px">{mark(t)}</h1>
      {f'<div id="box" class="abs box" style="left:56px;right:56px;bottom:{170 if h == 1350 else 420}px">{rows}</div>' if rows else ''}
      <div class="abs" style="left:56px;bottom:{40 if h == 1350 else 260}px">{seal(dark=False)}</div>
      <div class="abs" style="right:56px;bottom:{62 if h == 1350 else 282}px;font-weight:500;font-size:16px;color:rgba(255,255,255,.5)">{esc("Fonte: " + d.get("fonte_principal", "")) if d.get("fonte_principal") else ""}</div>
''', h=h)


CAPAS_TEXTO = ["preta", "amarela", "papel", "cidade"]


def cover_text(d, swipe=False, h=1350, variante=None):
    """Capa sem foto. Tem 4 visuais que o robô alterna para a grade não ficar repetida:
    preta (curvas do guizo), amarela, papel e cidade (ilustração, no máximo 1 a cada 4 posts).
    Jogo (d["confronto"]) ganha a capa de confronto com as cores dos times."""
    if d.get("confronto"):
        return cover_versus(d, swipe, h)
    v = variante or d.get("capa") or "cidade"
    t = d["titulo"]
    info = " · ".join(x for x in [d.get("onde"), d.get("quando")] if x)
    pin = "📍" if d.get("onde") else "🗓"  # só data, sem lugar: calendário (alfinete com data foi apontado na revisão de 03/12)
    st = h != 1350
    sw = lambda c: ('<div class="swipe" style="color:' + c + '">ARRASTA →</div>') if swipe else ''
    bg = asset("fundo_cidade.jpg")
    # o número leva a unidade junto (22h, 30 mm, 15 mil): "comércio até 22h" virou "22" + "comércio até h" (22/12)
    m = re.search(r"(R\$ ?\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s?%|\d{2,}(?:[.,]\d+)?(?:\s?(?:mil|mi|km|mm|°C|°|h|min|anos|dias))?(?![\w]))", plain(t))
    if v == "numero" and m and bg:  # número grande vira a capa (90%, R$ 129, 15 mil): enche a arte sem precisar de foto
        n = m.group(1).replace(" ", "")
        resto = plain(t).strip()  # o título fica inteiro embaixo do número: tirar o número deixava frase quebrada
        return page(f'''<div class="abs" style="inset:0;background:{K}"></div>
      <img class="abs" src="{bg.as_uri()}" style="left:0;top:{830 if not st else 1250}px;width:1080px;height:1350px;opacity:.9;
           -webkit-mask-image:linear-gradient(180deg,transparent 0,#000 22%);mask-image:linear-gradient(180deg,transparent 0,#000 22%)">
      <div class="abs" style="left:56px;top:{52 if not st else 200}px">{seal()}</div>
      <div class="abs" data-fit="max|{h - 170 if not st else h - 420}" style="left:56px;right:56px;top:{190 if not st else 380}px">
        {cat_tag(d)}
        <div style="font-weight:900;font-size:{300 if len(n) <= 4 else (230 if len(n) <= 6 else 170)}px;line-height:.9;letter-spacing:-12px;color:{Y};margin-top:26px">{esc(n)}</div>
        <h1 style="font-size:{fs(resto, [(24, 96), (40, 80), (999, 66)])}px;margin-top:18px">{esc(resto)}</h1>
        <div style="font-weight:600;font-size:34px;color:rgba(255,255,255,.88);margin-top:22px;line-height:1.3">{esc(d.get("subtitulo", ""))}</div>
        {f'<div style="font-weight:700;font-size:32px;color:{Y};margin-top:14px">{pin} {esc(info)}</div>' if info else ''}
      </div>
      <div class="handle">{HANDLE}</div>{sw(Y)}''', h=h)
    if v == "cidade" and bg:
        return page(f'''<div class="abs" style="inset:0;background:{K}"></div>
      <img class="abs" src="{bg.as_uri()}" style="left:0;top:{-170 if h == 1350 else 0}px;width:1080px;height:1350px">
      <div class="abs" style="left:0;right:0;top:{440 if h == 1350 else 750}px;height:260px;background:linear-gradient(180deg,rgba(17,17,17,0),#111)"></div>
      <div class="abs" style="left:56px;top:52px">{seal()}</div>
      <div class="abs" data-fit="min|{560 if h == 1350 else 860}" style="left:56px;right:56px;bottom:{150 if h == 1350 else 380}px">
        {cat_tag(d)}
        <h1 style="font-size:{fs(t, [(34, 124), (52, 106), (999, 90)])}px;margin-top:26px">{mark(t)}</h1>
        <div style="font-weight:600;font-size:34px;color:rgba(255,255,255,.85);margin-top:22px;line-height:1.3">{esc(d.get("subtitulo", ""))}</div>
        {f'<div style="font-weight:700;font-size:32px;color:{Y};margin-top:14px">{pin} {esc(info)}</div>' if info else ''}
      </div>
      <div class="handle">{HANDLE}</div>{sw(Y)}''', h=h)
    if v == "amarela":
        return page(f'''<div class="abs" style="inset:0;background:{Y}"></div>{texture(t + "a", 1080, h, tone="light")}
      <div class="abs" style="left:56px;top:52px">{seal()}</div>
      <div class="abs" style="right:56px;top:66px;font-weight:800;font-size:28px;letter-spacing:3px;color:{K}">{esc(d.get("selo", ""))}</div>
      <div class="abs" style="left:56px;top:{200 if not st else 400}px">{cat_tag(d, light=True)}</div>
      <h1 class="abs" data-fit="above|#sub" style="left:56px;right:56px;top:{290 if not st else 490}px;font-size:{fs(t, [(30, 150), (50, 124), (999, 100)])}px;color:{K};line-height:1.1">{mark(t, "#fff", K)}</h1>
      <div id="sub" class="abs" style="left:56px;right:56px;bottom:{150 if not st else 400}px;background:{K};border-radius:22px;padding:30px 36px">
        <div style="font-weight:700;font-size:36px;color:#fff;line-height:1.3">{esc(d.get("subtitulo", ""))}</div>
        {f'<div style="font-weight:800;font-size:32px;color:{Y};margin-top:12px">{pin} {esc(info)}</div>' if info else ''}</div>
      <div class="handle" style="color:{K}">{HANDLE}</div>{sw(K)}''', h=h)
    if v == "papel":
        return page(f'''<div class="abs" style="inset:0;background:{P}"></div>{texture(t + "p", 1080, h, tone="light")}
      <div class="abs" style="left:0;top:0;bottom:0;width:22px;background:{Y}"></div>
      <div class="abs" style="left:56px;top:52px">{seal()}</div>
      <div class="abs" style="left:56px;top:{220 if not st else 420}px">{cat_tag(d, light=True)}</div>
      <h1 class="abs" data-fit="above|#sub" style="left:56px;right:70px;top:{310 if not st else 510}px;font-size:{fs(t, [(30, 140), (50, 116), (999, 96)])}px;color:{K};line-height:1.1">{mark(t, K, Y)}</h1>
      <div id="sub" class="abs" style="left:56px;right:70px;bottom:{160 if not st else 410}px;border-top:6px solid {K};padding-top:26px">
        <div style="font-weight:700;font-size:36px;color:#222;line-height:1.3">{esc(d.get("subtitulo", ""))}</div>
        {f'<div style="font-weight:800;font-size:32px;color:{K};margin-top:12px">{pin} {esc(info)}</div>' if info else ''}</div>
      <div class="handle" style="color:{K}">{HANDLE}</div>{sw(K)}''', h=h)
    # preta: fundo escuro com as curvas do guizo
    return page(f'''<div class="abs" style="inset:0;background:radial-gradient(120% 80% at 100% 100%,#262626,{K} 62%)"></div>{texture(t, 1080, h)}
      <div class="abs" style="left:56px;top:52px">{seal()}</div>
      <div class="abs" style="right:56px;top:66px;font-weight:800;font-size:28px;letter-spacing:3px;color:{Y}">{esc(d.get("selo", ""))}</div>
      <div class="abs" data-fit="above|#sub" style="left:56px;right:56px;top:{230 if not st else 430}px">
        {cat_tag(d)}
        <h1 style="font-size:{fs(t, [(30, 146), (50, 120), (999, 98)])}px;margin-top:30px;line-height:1.1">{mark(t, K, Y)}</h1></div>
      <div id="sub" class="abs" style="left:56px;right:56px;bottom:{150 if not st else 400}px">
        <div style="font-weight:600;font-size:36px;color:rgba(255,255,255,.88);line-height:1.3">{esc(d.get("subtitulo", ""))}</div>
        {f'<div style="display:inline-block;margin-top:18px;background:{Y};color:{K};font-weight:800;font-size:30px;padding:10px 20px;border-radius:12px">{pin} {esc(info)}</div>' if info else ''}</div>
      <div class="handle">{HANDLE}</div>{sw(Y)}''', h=h)


def cover_versus(d, swipe=False, h=1350):
    """Capa de jogo: os dois times frente a frente, cada lado na cor do time (sem escudo: escudo é marca do clube)."""
    c = d["confronto"]
    a, b = c.get("a", ""), c.get("b", "")
    ca, cb = c.get("cor_a", "#1f6b3a"), c.get("cor_b", "#c8102e")
    ta, tb = c.get("texto_a", "#fff"), c.get("texto_b", "#fff")
    t = d["titulo"]
    info = " · ".join(x for x in [d.get("onde"), d.get("quando")] if x)
    pin = "📍" if d.get("onde") else "🗓"  # só data, sem lugar: calendário (alfinete com data foi apontado na revisão de 03/12)
    big = lambda n: int(min(104, 880 / max(len(n), 1)))
    o = 0 if h == 1350 else 230   # story: tudo desce para fugir da barra do Instagram
    bh = 760 + (220 if o else 0)
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>
      <div class="abs" style="left:0;top:0;width:1080px;height:{bh}px;background:{ca};clip-path:polygon(0 0,62% 0,38% 100%,0 100%)"></div>
      <div class="abs" style="left:0;top:0;width:1080px;height:{bh}px;background:{cb};clip-path:polygon(62% 0,100% 0,100% 100%,38% 100%)"></div>
      <div class="abs" style="left:0;top:0;width:1080px;height:{bh}px;background:repeating-linear-gradient(115deg,rgba(255,255,255,.06) 0 18px,transparent 18px 46px)"></div>
      <div class="abs" style="left:56px;top:{52 + o}px">{seal()}</div>
      <div class="abs" style="right:56px;top:{66 + o}px;font-weight:800;font-size:28px;letter-spacing:3px;color:#fff;text-shadow:0 2px 8px rgba(0,0,0,.4)">{esc(d.get("selo", ""))}</div>
      <div class="abs" style="left:56px;top:{200 + o}px;width:900px;font-weight:900;letter-spacing:-3px;line-height:.95;font-size:{big(a)}px;color:{ta};text-shadow:0 4px 18px rgba(0,0,0,.35)">{esc(a)}</div>
      <div class="abs" style="right:56px;top:{540 + o}px;width:900px;text-align:right;font-weight:900;letter-spacing:-3px;line-height:.95;font-size:{big(b)}px;color:{tb};text-shadow:0 4px 18px rgba(0,0,0,.35)">{esc(b)}</div>
      <div class="abs" style="left:465px;top:{345 + o}px;width:150px;height:150px;border-radius:50%;background:{Y};color:{K};display:flex;align-items:center;justify-content:center;font-weight:900;font-size:86px;box-shadow:0 10px 40px rgba(0,0,0,.5)">X</div>
      <div class="abs" style="left:0;right:0;top:{bh - 60}px;height:120px;background:linear-gradient(180deg,rgba(17,17,17,0),#111)"></div>
      <div class="abs" data-fit="max|{h - 110 if not o else h - 270}" style="left:56px;right:56px;top:{bh + 70}px">
        {cat_tag(d)}
        <h1 style="font-size:{fs(t, [(34, 96), (52, 84), (999, 72)])}px;margin-top:22px">{mark(t)}</h1>
        {f'<div style="font-weight:800;font-size:32px;color:{Y};margin-top:18px">{pin} {esc(info)}</div>' if info else ''}</div>
      <div class="handle">{HANDLE}</div>{'<div class="swipe" style="color:' + Y + '">ARRASTA →</div>' if swipe else ''}
      {f'<div class="abs" style="left:0;right:0;bottom:170px;text-align:center"><span class="tag" style="background:{Y};color:{K};font-size:34px;padding:16px 30px">{esc(d.get("story_chamada", ""))}</span></div>' if o and d.get("story_chamada") else ''}''', h=h)


def _paragrafos(txt):
    """Quebra o texto em 2 parágrafos (metade das frases em cada) para ler melhor no slide."""
    frases = [f for f in re.split(r"(?<=[.!?])\s+", (txt or "").strip()) if f]
    if len(frases) < 2:
        return esc(txt)
    meio = (len(frases) + 1) // 2
    blocos = [" ".join(frases[:meio]), " ".join(frases[meio:])]
    return "".join(f'<p style="margin:{0 if i == 0 else 34}px 0 0">{esc(b)}</p>' for i, b in enumerate(blocos))


def detail(d):
    """2º slide: o que se sabe, em fundo papel."""
    txt = d.get("slide2_texto", "")
    return page(f'''<div class="abs" style="inset:0;background:{P}"></div>{texture(txt, tone="light")}
      <div class="abs" style="left:56px;top:56px">{seal()}</div>
      <div class="abs" data-fit="max|1220" style="left:56px;right:56px;top:210px;color:{K}">
        <div style="font-weight:900;font-size:70px;letter-spacing:-2px">O que se <span style="background:{Y};padding:0 10px">sabe</span></div>
        <div style="font-weight:600;font-size:44px;line-height:1.42;margin-top:40px">{_paragrafos(txt)}</div>
      </div>
      <div class="abs" style="left:56px;bottom:56px;font-weight:500;font-size:16px;color:#777">{esc("Fonte: " + d.get("fonte_principal", "")) if d.get("fonte_principal") else ""}</div>
      <div class="swipe" style="color:{K}">ARRASTA →</div>''')


def cta_segue(frase="O que rola em Cascavel, todo dia no teu feed"):
    return page(f'''<div class="abs" style="inset:0;background:{Y}"></div>
      <div class="abs" style="left:0;right:0;top:90px;display:flex;justify-content:center"><div style="width:230px;height:230px;border-radius:50%;background:{K};display:flex;align-items:center;justify-content:center">{guizo(130)}</div></div>
      <h1 class="abs" style="left:56px;right:56px;top:390px;text-align:center;font-size:150px;letter-spacing:-6px;line-height:.92;color:{K}">Segue o guizo</h1>
      <div class="abs" style="left:90px;right:90px;top:715px;text-align:center;font-weight:700;font-size:44px;line-height:1.3;color:{K}">{esc(frase)}</div>
      <div class="abs" style="left:0;right:0;top:930px;display:flex;justify-content:center"><span style="background:{K};color:{Y};border-radius:60px;padding:26px 54px;font-weight:900;font-size:50px">{HANDLE}</span></div>
      <div class="abs" style="left:0;right:0;bottom:90px;text-align:center;font-weight:800;font-size:34px;color:{K}">Viu algo acontecendo? Manda no direct 📣</div>''')


def cta(n=None, total=None):
    """Último slide: sempre "Segue o guizo" (regra do dono; a versão antiga alternava com o pedido de pauta)."""
    return cta_segue()


def cta_pauta():
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{texture("cta")}
      <div class="abs" style="left:0;right:0;top:120px;display:flex;justify-content:center">{guizo(170)}</div>
      <h1 class="abs" style="left:56px;right:56px;top:450px;text-align:center;font-size:96px">Viu algo <span style="color:{Y}">acontecendo</span> em Cascavel?</h1>
      <div class="abs" style="left:80px;right:80px;top:790px;text-align:center;font-weight:700;font-size:40px;line-height:1.4;color:#ddd">
        Manda no direct ou marca o <span style="color:{Y}">{HANDLE}</span> no seu story que a gente espalha 📣</div>
      <div class="abs" style="left:0;right:0;bottom:90px;display:flex;justify-content:center;gap:18px">
        <span class="tag" style="background:{Y};color:{K}">SEGUE</span><span class="tag" style="background:#222;color:#fff">SALVA</span>
        <span class="tag" style="background:#222;color:#fff">COMPARTILHA</span></div>''')


# ---------------------------------------------------------------- agenda
EMO = {"SHOW": "🎤", "FESTA": "🎉", "TEATRO": "🎭", "FEIRA": "🛍", "GASTRONOMIA": "🍔", "ESPORTE": "⚽", "FAMÍLIA": "👨‍👩‍👧", "CULTURA": "🎨"}


def agenda_cover(a, periodo):
    cats = []
    for e in a["eventos"]:
        c = e.get("categoria", "").upper()
        if c and c not in cats:
            cats.append(c)
    tags = "".join(f'<span class="tag" style="background:rgba(255,255,255,.1);color:#fff;border:2px solid rgba(255,255,255,.2)">{esc(c)}</span>' for c in cats[:4])
    return page(f'''<div class="abs" style="inset:0;background:radial-gradient(110% 70% at 90% 100%,#2a2a2a,{K} 60%)"></div>{texture(periodo)}
      <div class="abs" style="left:56px;top:52px">{seal()}</div>
      <div class="abs" style="right:56px;top:66px;font-weight:800;font-size:30px;letter-spacing:3px;color:{Y}">{esc(periodo.upper())}</div>
      <h1 class="abs" style="left:56px;right:56px;top:200px;font-size:172px;color:#fff">O QUE<br>FAZER EM<br><span style="background:{Y};color:{K};padding:0 16px">CASCAVEL</span></h1>
      <div class="abs" style="left:56px;top:800px;font-weight:800;font-size:50px;color:#fff">{len(a["eventos"])} rolês pra você 👇</div>
      <div class="abs" style="left:56px;right:56px;bottom:130px;display:flex;gap:16px;flex-wrap:wrap">{tags}</div>
      <div class="handle">{HANDLE}</div><div class="swipe" style="color:{Y}">ARRASTA →</div>''')


def agenda_item(e, i, total):
    rows = "".join(f'<div style="margin-top:26px"><div class="lbl">{lbl}</div><div class="val">{esc(v)}</div></div>'
                   for lbl, v in [("🗓 QUANDO", e.get("quando")), ("📍 ONDE", e.get("onde")), ("🎟 ENTRADA", e.get("preco"))] if v)
    cat = e.get("categoria", "").upper()
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{texture(e.get("nome", ""))}
      <div class="abs" style="left:56px;top:52px">{seal(dark=False)}</div>
      <div class="abs" style="right:56px;top:66px;font-weight:800;font-size:28px;color:#777">{i}/{total}</div>
      <div class="abs" style="left:56px;top:190px"><span class="tag" style="background:{Y};color:{K}">{EMO.get(cat, "✨")} {esc(cat or "ROLÊ")}</span></div>
      <h1 class="abs" style="left:56px;right:56px;top:290px;font-size:{fs(e["nome"], [(18, 120), (32, 98), (999, 80)])}px">{esc(e["nome"])}</h1>
      <div class="abs box" style="left:56px;right:56px;bottom:270px">{rows}</div>
      <div class="abs" style="left:56px;right:56px;bottom:150px;font-weight:700;font-size:36px;color:{Y}">{esc(e.get("por_que_ir", ""))}</div>
      <div class="abs" style="left:56px;bottom:56px;font-weight:500;font-size:16px;color:#666">{esc("Fonte: " + e.get("fonte", "")) if e.get("fonte") else ""}</div>
      <div class="swipe" style="color:{Y}">PRÓXIMO →</div>''')


# ---------------------------------------------------------------- story
def _dia_curto(e):
    d = _data(e)
    return f"{DIAS_CURTO[d.weekday()]} {d.day:02d}" if d else ""


def capa_reel_mosaico(titulo, periodo, eventos, h=1920):
    """Capa do reel com 3 rolês de verdade empilhados (foto + nome). A grade do perfil corta 240px em cima e embaixo."""
    evs = [e for e in eventos if e.get("img")][:3]
    alt, faixas = 330, ""
    for i, e in enumerate(evs):
        topo = 250 if i == 0 else 0  # a 1ª foto sobe até o alto da tela (parte que a grade corta)
        faixas += (f'<div class="abs" style="left:0;top:{250 + i * (alt + 10) - topo}px;width:1080px;height:{alt + topo}px;overflow:hidden">'
                   f'<img src="{esc(e["img"])}" style="width:1080px;height:{alt + topo}px;object-fit:cover;object-position:{esc(e.get("foco") or "50% 35%")}">'
                   f'<div class="abs" style="inset:0;background:linear-gradient(90deg,rgba(17,17,17,.88) 0%,rgba(17,17,17,.55) 48%,rgba(17,17,17,0) 85%)"></div>'
                   f'<div class="abs" style="left:56px;top:{topo}px;bottom:0;width:640px;display:flex;flex-direction:column;justify-content:center">'
                   f'<div style="font-weight:900;font-size:34px;color:{Y};letter-spacing:1px">{esc(" · ".join(x for x in (_dia_curto(e), str(e.get("hora") or "")) if x))}</div>'
                   f'<div style="font-weight:900;font-size:{54 if len(str(e["nome"])) < 26 else 44}px;line-height:1.05;letter-spacing:-1.5px;margin-top:6px">{esc(str(e["nome"])[:52])}</div></div></div>')
    mais = len(eventos) - len(evs)
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{faixas}
      <div class="abs" style="right:44px;top:276px">{seal()}</div>
      <div class="abs" style="left:0;right:0;top:{250 + 3 * (alt + 10)}px;bottom:0;background:{Y}"></div>
      <div class="abs" data-fit="max|1660" style="left:56px;right:56px;top:{250 + 3 * (alt + 10) + 40}px;color:{K}"><h1 style="color:{K};font-size:{118 if len(plain(titulo)) < 24 else 96}px;letter-spacing:-4px;line-height:.95">{esc(plain(titulo))}</h1>
      <div style="font-weight:800;font-size:42px;margin-top:20px">{esc(periodo)}{f" · e mais {mais}" if mais > 0 else ""}</div></div>''', h=h)


def capa_reel_lista(titulo, periodo, eventos, img, credit="", h=1920):
    """Capa do reel em lista: título no alto e os nomes dos rolês grandes sobre a foto escurecida."""
    eventos = sorted(eventos, key=lambda e: (str(e.get("data", ""))[:10] or "9", str(e.get("hora") or "")))
    itens = "".join(f'<div style="display:flex;gap:28px;align-items:baseline;padding:20px 0;border-top:2px solid rgba(255,255,255,.22)">'
                    f'<div style="width:170px;flex:none;font-weight:900;font-size:42px;color:{Y};white-space:nowrap">{_dia_curto(e)}</div>'
                    f'<div style="font-weight:900;font-size:50px;line-height:1.08;letter-spacing:-1.5px">{esc(str(e["nome"])[:46])}</div></div>' for e in eventos[:5])
    mais = len(eventos) - 5
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>
      <img class="abs" src="{esc(img)}" style="left:0;top:0;width:1080px;height:{h}px;object-fit:cover">
      <div class="abs" style="inset:0;background:linear-gradient(180deg,rgba(17,17,17,.42) 0%,rgba(17,17,17,.62) 45%,rgba(17,17,17,.92) 100%)"></div>
      <div class="abs" style="left:56px;top:270px">{seal()}</div>
      <div class="abs" data-fit="max|1650" style="left:56px;right:56px;top:390px"><h1 style="font-size:{128 if len(plain(titulo)) < 24 else 102}px;letter-spacing:-5px;line-height:.94">{mark(titulo)}</h1>
      <div style="display:inline-block;background:{Y};color:{K};font-weight:900;font-size:40px;border-radius:40px;padding:12px 30px;margin:30px 0 34px">{esc(periodo)}</div>{itens}
      {f'<div style="border-top:2px solid rgba(255,255,255,.22);padding-top:20px;font-weight:800;font-size:40px;color:#ddd">e mais {mais} no vídeo</div>' if mais > 0 else ""}</div>
      {f'<div class="abs" style="right:20px;bottom:250px;font-size:15px;color:rgba(255,255,255,.4)">{esc(credit)}</div>' if credit else ""}''', h=h)


def story_from(kind, d, img=None, credit=""):
    """Story do post: NÃO repete a capa do feed. Foto em cartão inclinado + título + gancho (sem selo "post novo" nem "vê no feed")."""
    t = d["titulo"]
    gancho = d.get("story_pergunta") or d.get("subtitulo") or ""
    # arte inteira dentro do cartão (sem cortar o banner), com a própria imagem desfocada preenchendo o fundo
    foto = (f'<div style="position:absolute;inset:-40px;background:url(\'{esc(img)}\') center/cover;filter:blur(26px) brightness(.6)"></div>'
            f'<img src="{esc(img)}" style="position:relative;width:100%;height:100%;object-fit:contain;display:block">' if img else
            f'<div style="width:100%;height:100%;background:{Y};display:flex;align-items:center;justify-content:center">{guizo(220, K)}</div>')
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{texture(t + "story", 1080, 1920)}
      <div class="abs" style="left:56px;top:130px">{seal()}</div>
      <div class="abs" style="left:230px;width:620px;top:300px;height:775px;transform:rotate(-3deg);border-radius:28px;overflow:hidden;position:absolute;
           border:10px solid #fff;box-shadow:0 30px 60px rgba(0,0,0,.6)">{foto}</div>
      <div class="abs" data-fit="max|1700" style="left:56px;right:56px;top:1130px">
        {cat_tag(d, 30)}
        <h1 style="font-size:{fs(t, [(34, 96), (52, 84), (999, 72)])}px;margin-top:24px">{mark(t)}</h1>
        {f'<div style="font-weight:700;font-size:40px;color:#cfcfcf;margin-top:26px;line-height:1.3">{esc(gancho)}</div>' if gancho else ''}
        {"".join(f'<div style="display:inline-block;margin:30px 14px 0 0;background:{Y};color:{K};border-radius:14px;padding:12px 24px;font-weight:900;font-size:40px">@{esc(m.lstrip("@"))}</div>' for m in (d.get("marcar") or [])[:2])}
      </div>
      {f'<div class="abs" style="left:56px;bottom:100px;font-size:13px;color:rgba(255,255,255,.35)">{esc(credit)}</div>' if credit else ''}''', h=1920)


def _onde(e):
    return (f'<br><span style="font-weight:600;font-size:28px;color:#9a9a9a">{esc(e["onde"])}</span>'
            if e.get("onde") else "")


def story_semana_cover(periodo, eventos, titulo="A semana em"):
    """1º story da segunda: a semana em Cascavel (vai para o destaque A SEMANA)."""
    lista = "".join(f'<div style="display:flex;gap:22px;align-items:baseline;margin-top:26px">'
                    f'<span style="font-weight:800;font-size:30px;color:{Y};min-width:150px">{esc(e.get("dia", ""))}</span>'
                    f'<span style="font-weight:700;font-size:38px;line-height:1.2">{esc(e["nome"])}'
                    f'{_onde(e)}</span></div>' for e in eventos[:7])
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{texture(periodo, 1080, 1920)}
      <div class="abs" style="left:56px;top:130px">{seal()}</div>
      <div class="abs" style="left:56px;right:56px;top:300px">
        <div style="font-weight:800;font-size:34px;letter-spacing:4px;color:{Y}">{esc(periodo.upper())}</div>
        <h1 style="font-size:130px;margin-top:20px">{titulo}<br><span style="background:{Y};color:{K};padding:0 14px">Cascavel</span></h1>
        <div style="margin-top:60px">{lista}</div>
      </div>
''', h=1920)


def story_semana_item(e, i, total):
    """Um evento por story. Com foto (banner, atração ou edição anterior), a foto ocupa o topo e o layout desce."""
    rows = "".join(f'<div style="margin-top:28px"><div class="lbl">{lbl}</div><div class="val" style="font-size:44px">{esc(v)}</div></div>'
                   for lbl, v in [("QUANDO", e.get("quando")), ("ENTRADA", e.get("preco"))] if v)
    cat = (e.get("categoria") or "ROLÊ").upper()
    dest = "".join(f'<div style="font-weight:600;font-size:34px;color:#d6d6d6;margin-top:12px">'
                   f'<span style="color:{Y}">•</span> {esc(x)}</div>' for x in (e.get("destaques") or [])[:2] if x)
    img = e.get("img")
    top = 830 if img else 380
    foto = (f'''<img class="abs" src="{esc(img)}" style="left:0;top:0;width:1080px;height:1000px;object-fit:cover">
      <div class="abs" style="left:0;right:0;top:0;height:300px;background:linear-gradient(180deg,rgba(17,17,17,.7),rgba(17,17,17,0))"></div>
      <div class="abs" style="left:0;right:0;top:620px;height:380px;background:linear-gradient(180deg,rgba(17,17,17,0),{K})"></div>
''' if img else "")
    rod = " · ".join(x for x in [("Fonte: " + e["fonte"]) if e.get("fonte") else "", e.get("credito", "") if img else ""] if x)
    tex = "" if img else texture(e["nome"] + str(i), 1080, 1920)
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{tex}{foto}
      <div class="abs" style="left:56px;top:130px">{seal()}</div>
      <div class="abs" style="right:56px;top:150px;font-weight:800;font-size:30px;color:{"#fff" if img else "#777"}">{i}/{total}</div>
      <div class="abs" style="left:56px;right:56px;top:{top}px">
        <span class="tag" style="background:{K if img else "transparent"};color:#fff;border:3px solid #fff;font-size:30px">{esc(cat)}</span>
        <h1 style="font-size:{fs(e["nome"], [(18, 128 if img else 140), (32, 104 if img else 112), (999, 86 if img else 92)])}px;margin-top:30px">{esc(e["nome"])}</h1>
        {f'<div style="font-weight:800;font-size:44px;color:{Y};margin-top:20px">📍 {esc(e["onde"])}</div>' if e.get("onde") else ''}
        <div class="box" style="margin-top:{36 if img else 60}px;padding:22px 36px 30px">{rows}</div>
        {f'<div style="font-weight:700;font-size:40px;color:{Y};margin-top:36px;line-height:1.3">{esc(e.get("por_que_ir", ""))}</div>' if e.get("por_que_ir") else ''}
        {dest}
      </div>
      <div class="abs" style="left:56px;bottom:140px;font-weight:500;font-size:17px;color:#666">{esc(rod)}</div>''', h=1920)


def story_weather(w):
    """Story das 7h: tempo do dia em Cascavel (fundo escuro, amarelo só no destaque)."""
    tag = 'background:rgba(255,255,255,.1);color:#fff;font-size:34px;border:2px solid rgba(255,255,255,.18)'
    return page(f'''<div class="abs" style="inset:0;background:radial-gradient(120% 70% at 85% 95%,#2a2a2a,{K} 60%)"></div>{texture(w["dia"], 1080, 1920)}
      <div class="abs" style="left:56px;top:120px">{seal()}</div>
      <div class="abs" style="left:56px;right:56px;top:300px;color:#fff">
        <div style="font-weight:800;font-size:44px">Bom dia, <span style="color:{Y}">Cascavel</span></div>
        <div style="font-weight:700;font-size:36px;margin-top:10px;color:#9a9a9a">{esc(w["dia"])}</div>
        <div style="font-weight:900;font-size:330px;letter-spacing:-14px;line-height:1;margin-top:60px;color:{Y}">{w["max"]}°</div>
        <div style="font-weight:800;font-size:56px">mínima de {w["min"]}° · {esc(w["descricao"])}</div>
        <div style="margin-top:70px;display:flex;gap:24px;flex-wrap:wrap">
          <span class="tag" style="{tag}">☔ chuva {w["chuva"]}%</span>
          <span class="tag" style="{tag}">💨 rajada {w["vento"]} km/h</span></div>
        <div style="font-weight:800;font-size:46px;margin-top:90px;line-height:1.25;max-width:520px">{esc(w["dica"])}</div>
      </div>
      <div class="abs" style="right:0;bottom:150px">{mascot("mascote_frio" if w["min"] <= 12 else "mascote", 540)}</div>
      <div class="abs" style="left:56px;bottom:120px;font-weight:700;font-size:28px;color:#777">{HANDLE} · fonte: Open-Meteo</div>''',
                h=1920)


# ---------------------------------------------------------------- render
TEMA = ""  # @ do parceiro de colab deste post (usa_tema); vazio = visual normal do guizo


def ficha_parceiro(perfil: str) -> dict:
    """Ficha visual do perfil convidado (config/parceiros_visual.yaml), ou {}."""
    import yaml
    try:
        return (yaml.safe_load((ROOT / "config" / "parceiros_visual.yaml").read_text(encoding="utf-8")) or {}).get(str(perfil).lstrip("@").lower(), {})
    except Exception:
        return {}


def usa_tema(perfil: str) -> bool:
    global TEMA
    TEMA = str(perfil or "").lstrip("@").lower()
    return bool(ficha_parceiro(TEMA).get("cor"))


def tema(html_: str, perfil: str) -> str:
    """Fundo escuro da página na cor do parceiro. Selo, letra, amarelo e a última página continuam do guizo.
    28/12: o Planeta Park, todo colorido, recebeu uma capa preta e o Rafael teve de pedir pra refazer duas vezes."""
    cor = str(ficha_parceiro(perfil).get("cor") or "").lower()
    if not re.fullmatch(r"#[0-9a-f]{6}", cor) or cor == K.lower():
        return html_
    r, g, b = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
    esc_ = "#%02x%02x%02x" % tuple(int(v * .62) for v in (r, g, b))
    rgb = f"rgba({r},{g},{b},"
    cabeca, sep, corpo = html_.partition("<body>")
    corpo = re.sub(r"radial-gradient\(120% 70% at 100% 100%,#2b2410,[^)]*\)", f"linear-gradient(180deg,{cor} 35%,{esc_})", corpo)
    corpo = re.sub(r"(?:linear|radial)-gradient\((?:[^()]|\([^()]*\))*\)", lambda m: re.sub(re.escape(K) + r"\b", cor, m.group(0), flags=re.I), corpo)
    corpo = corpo.replace(f"inset:0;background:{K}", f"inset:0;background:{cor}").replace("#0b0b0b", cor).replace("rgba(11,11,11,", rgb).replace("rgba(17,17,17,", rgb)
    corpo = corpo.replace("rgba(0,0,0,.7) 76%,rgba(0,0,0,.92) 100%", f"{rgb}.8) 76%,{rgb}.97) 100%")
    corpo = corpo.replace("background:#1c1c1c", "background:rgba(0,0,0,.38)").replace("2px solid #2a2a2a", "2px solid rgba(255,255,255,.2)").replace("color:#aaa", "color:rgba(255,255,255,.82)").replace("color:#bbb", "color:rgba(255,255,255,.8)")
    return cabeca + sep + corpo


def shoot(pages: list[str], out_dir: Path, prefix: str, h=1350) -> list[Path]:
    if TEMA:
        pages = [tema(x, TEMA) for x in pages]
    out_dir.mkdir(parents=True, exist_ok=True)
    files = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": h})
        for i, html_ in enumerate(pages):
            hh = 1920 if "height:1920px" in html_[:2000] else h
            pg.set_viewport_size({"width": 1080, "height": hh})
            f = out_dir / f"{prefix}_{i + 1:02d}.html"
            f.write_text(html_, encoding="utf-8")
            pg.goto(f.as_uri())
            try:
                pg.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass
            pg.wait_for_timeout(400)
            png = f.with_suffix(".png")
            pg.screenshot(path=str(png))
            jpg = png.with_suffix(".jpg")
            Image.open(png).convert("RGB").save(jpg, quality=90)
            png.unlink()
            f.unlink()
            files.append(jpg)
        b.close()
    return files


# ---------------------------------------------------------------- agenda v2 (lista com horário, estilo "agenda da semana")
MESES = ["", "JANEIRO", "FEVEREIRO", "MARÇO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO"]
DIAS_LONGO = ["SEGUNDA-FEIRA", "TERÇA-FEIRA", "QUARTA-FEIRA", "QUINTA-FEIRA", "SEXTA-FEIRA", "SÁBADO", "DOMINGO"]
DIAS_CURTO = ["SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM"]


def _data(e):
    from datetime import date
    try:
        return date.fromisoformat(str(e.get("data", ""))[:10])
    except Exception:
        return None


def _dias(eventos):
    """Agrupa por dia, na ordem: [(date|None, [eventos])]."""
    grupos = {}
    for e in eventos:
        grupos.setdefault(_data(e), []).append(e)
    chaves = sorted([k for k in grupos if k], key=lambda d: d) + ([None] if None in grupos else [])
    def hora(e):
        m = re.match(r"(\d{1,2})\s*[h:]?\s*(\d{2})?", str(e.get("hora") or ""))
        return (int(m.group(1)), int(m.group(2) or 0)) if m else (99, 0)
    return [(k, sorted(grupos[k], key=hora)) for k in chaves]


def _polaroid(img, left, top, w, hgt, rot, fallback=""):
    foto = (f'<div style="position:absolute;inset:-40px;background:url(\'{esc(img)}\') center/cover;filter:blur(24px) brightness(.6)"></div>'
            f'<img src="{esc(img)}" style="position:relative;width:100%;height:100%;object-fit:contain">' if img else
            f'<div style="width:100%;height:100%;background:{Y};display:flex;align-items:center;justify-content:center;'
            f'flex-direction:column;gap:20px">{guizo(120, K)}<div style="font-weight:900;font-size:30px;color:{K};text-align:center;padding:0 20px">{esc(fallback)}</div></div>')
    return (f'<div class="abs" style="left:{left}px;top:{top}px;width:{w}px;height:{hgt}px;transform:rotate({rot}deg);background:#fff;'
            f'padding:14px 14px 56px;border-radius:8px;box-shadow:0 26px 60px rgba(0,0,0,.55)">'
            f'<div style="position:relative;width:100%;height:100%;overflow:hidden;border-radius:4px">{foto}</div></div>')


def agenda_fim(h=1350):
    """Último slide da agenda: a promessa que faz a pessoa seguir (toda quinta tem agenda). Feito pra quem chega por anúncio."""
    o = 0 if h == 1350 else 380  # story: tudo desce pra fugir da barra do Instagram
    return page(f'''<div class="abs" style="inset:0;background:{Y}"></div>{texture("agenda-fim", 1080, h, tone="light")}
      <div class="abs" style="left:56px;top:{52 + o}px">{seal()}</div>
      <div class="abs" style="left:56px;right:56px;top:{190 + o}px;color:{K}">
        <div style="font-weight:800;font-size:52px">{"Todo dia tem" if h == 1920 else "Toda quinta tem"}</div>
        <h1 style="font-size:150px;line-height:1.06;margin-top:10px;color:{K}">agenda<br><span style="background:{K};color:{Y};padding:0 18px">aqui</span></h1>
        <div style="font-weight:700;font-size:42px;line-height:1.35;margin-top:36px;max-width:640px">Show, festa, feira e rolê de graça em Cascavel, tudo num post só.</div>
        <div style="font-weight:800;font-size:40px;margin-top:28px;line-height:1.5;max-width:700px">Segue o <span style="background:{K};color:{Y};padding:2px 12px">{HANDLE}</span> e não fica em casa</div>
      </div>
      {mascot("mascote_apontando", 330, f"position:absolute;right:20px;bottom:{120 + o}px")}
      <div class="abs" style="left:0;right:0;bottom:{50 + o}px;display:flex;justify-content:center;gap:18px">
        <span class="tag" style="background:{K};color:{Y}">SEGUE</span><span class="tag" style="background:{K};color:#fff">SALVA</span>
        <span class="tag" style="background:{K};color:#fff">MANDA PRA ALGUÉM</span></div>''', h=h)


def agenda_capa(titulo, intervalo, mes, eventos, h=1350, gancho=""):
    """Capa: 3 fotos tipo polaroid dos eventos, nº de eventos e o período bem grande.
    Com `gancho` (ex.: '10 rolês pra não ficar em casa'), a frase vira a manchete e a data fica de apoio: quem não segue
    a página (anúncio, explorar) precisa entender em 1 segundo o que ganha arrastando."""
    # fotos/banners dos eventos de ponta a ponta, sem moldura (polaroid com fitinha foi reprovado: "feio").
    # 3 fotos = uma larga em cima e duas embaixo; 2 = lado a lado; 1 = tela cheia. Tudo se dissolve no preto do título.
    # foto limpa ganha de cartaz: três cartazes cheios de texto embaralhados atrás do título não se leem
    limpas = [e["img"] for e in eventos if e.get("img") and e.get("cheia")]
    fotos = (limpas or [e["img"] for e in eventos if e.get("img")])[:3]
    story = h == 1920
    o = 0  # fotos sempre do topo (no story, a faixa preta de cima ficava vazia)
    alt = 1180 if story else 880
    t = alt - 30  # onde começa o título
    lab = 230 if story else 56  # etiquetas de cima: no story, abaixo da barra do Instagram
    def _f(src, l, t, w, hh, pos="50% 14%" if limpas else "50% 30%"):  # foto IA tem o rosto no alto
        return (f'<img class="abs" src="{esc(src)}" style="left:{l}px;top:{t + o}px;width:{w}px;height:{hh}px;object-fit:cover;'
                f'object-position:{pos};filter:saturate(1.1) contrast(1.03)">')
    if len(fotos) >= 3:
        c = 700 if story else 520
        pol = _f(fotos[0], 0, 0, 1080, c) + _f(fotos[1], 0, c + 6, 537, alt - c - 6) + _f(fotos[2], 543, c + 6, 537, alt - c - 6)
    elif len(fotos) == 2:
        pol = _f(fotos[0], 0, 0, 537, alt) + _f(fotos[1], 543, 0, 537, alt)
    elif fotos:
        pol = _f(fotos[0], 0, 0, 1080, alt, "50% 35%")
    else:
        pol = ""
    pol += (f'<div class="abs" style="left:0;right:0;top:{o}px;height:190px;background:linear-gradient(180deg,rgba(0,0,0,.72),rgba(0,0,0,0))"></div>'
            f'<div class="abs" style="left:0;right:0;top:{alt - 360}px;height:364px;background:linear-gradient(180deg,rgba(17,17,17,0) 0%,rgba(17,17,17,.7) 60%,{K} 96%)"></div>') if fotos else ""
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{"" if fotos else texture(intervalo)}
      {pol}
      <div class="abs" style="left:{36 if story and fotos else 56}px;top:{lab - (16 if story and fotos else 0)}px;font-weight:800;font-size:30px;letter-spacing:{4 if story else 6}px;color:#fff;display:flex;align-items:center;gap:16px;text-shadow:0 2px 10px rgba(0,0,0,.6){";background:rgba(17,17,17,.88);border-radius:18px;padding:16px 24px" if story and fotos else ""}">{guizo(34)} {esc(titulo.upper())}</div>
      <div class="abs" style="right:56px;top:{lab - 10}px;background:{Y};color:{K};border-radius:50px;padding:14px 30px;font-weight:900;font-size:32px;letter-spacing:3px">{len(eventos)} EVENTOS</div>
      {(f'''<div class="abs" data-fit="max|{1640 if story else 1230}" style="left:56px;right:170px;top:{t}px">
        <h1 style="font-size:{fs(gancho, [(20, 124), (30, 106), (999, 92)])}px;line-height:1.0">{mark(gancho)}</h1>
        <div style="font-weight:900;font-size:50px;letter-spacing:-1px;margin-top:22px;color:{Y}">{esc(intervalo)} {esc(mes)} · CASCAVEL</div></div>''') if gancho else (f'''<div class="abs" style="left:56px;right:56px;top:{850 + o}px;font-weight:900;letter-spacing:-6px;line-height:.9;font-size:{170 if len(intervalo) <= 8 else 130}px">{esc(intervalo)}
        <span style="font-size:96px;letter-spacing:-3px;color:{Y}">{esc(mes)}</span></div>
      <div class="abs" style="left:56px;top:{1060 + o}px;font-weight:900;font-size:76px;letter-spacing:-2px">📍 CASCAVEL</div>''')}
      <div class="abs" style="right:56px;bottom:{56 if h == 1350 else 260}px;width:84px;height:84px;border-radius:50%;background:{Y};color:{K};display:flex;align-items:center;justify-content:center;font-weight:900;font-size:46px">→</div>''', h=h)


def _local(e, size):
    if not e.get("onde"):
        return ""
    return f'<div style="font-weight:600;font-size:{size}px;color:#a8a8a8;margin-top:6px">📍 {esc(e["onde"])}</div>'


def agenda_grade(titulo, periodo, eventos, h=1350):
    """Uma arte com TODOS os eventos: dia, horário, nome e local (estilo programação da prefeitura)."""
    grupos = _dias(eventos)
    n = len(eventos)
    story = h == 1920
    if story:
        fz = 60 if n <= 4 else (52 if n <= 6 else (44 if n <= 9 else 38))
    else:
        fz = 46 if n <= 4 else (40 if n <= 6 else (37 if n <= 8 else 30))
    linhas = ""
    for d, evs in grupos:
        dia = (f"{DIAS_CURTO[d.weekday()]}<br><span style='font-size:{fz + 22}px'>{d.day:02d}</span>" if d else
               f"<span style='font-size:{30 if story else 24}px;letter-spacing:0'>EM<br>CARTAZ</span>")
        itens = "".join(
            f'<div style="display:flex;gap:22px;align-items:flex-start;padding:{(30 if n <= 4 else 22) if story else (14 if n > 8 else 18)}px 0;border-top:2px solid rgba(255,255,255,.08)">'
            f'<div style="flex:1"><div style="font-weight:800;font-size:{fz}px;line-height:1.08">{esc(e["nome"])}</div>'
            f'{_local(e, fz - 12)}</div>'  # hora à direita e só quando existe: o "—" na frente parecia erro (31/12)
            + (f'<div style="font-weight:900;font-size:{fz}px;color:{Y};letter-spacing:-1px;white-space:nowrap">{esc(e["hora"])}</div>' if e.get("hora") else "") + '</div>'
            for e in evs)
        linhas += (f'<div style="display:flex;gap:26px;margin-top:22px">'
                   f'<div style="min-width:150px;max-width:150px;overflow:hidden;background:{Y};color:{K};border-radius:18px;padding:18px 8px;text-align:center;'
                   f'font-weight:900;font-size:{fz - 6}px;line-height:1;align-self:stretch;display:flex;flex-direction:column;justify-content:center">{dia}</div>'
                   f'<div style="flex:1">{itens}</div></div>')
    top = 240 if story else 60
    return page(f'''<div class="abs" style="inset:0;background:radial-gradient(120% 70% at 100% 100%,#2b2410,{K} 60%)"></div>
      <div class="abs" style="left:56px;right:56px;top:{top}px">
        <div style="display:flex;justify-content:space-between;align-items:center">{seal()}<span style="font-weight:800;font-size:28px;letter-spacing:4px;color:{Y}">{esc(periodo.upper())}</span></div>
        <h1 style="font-size:{104 if story else 88}px;margin-top:{40 if story else 28}px">{esc(titulo)}</h1>
        <div id="lista" data-fit="max|{h - 300 if story else h - 90}" style="margin-top:{30 if story else 14}px">{linhas}</div>
      </div>
      {f'<div class="abs" style="left:56px;right:56px;bottom:230px;text-align:center;font-weight:800;font-size:40px;color:{Y}">manda pra quem vai com você 👀</div>' if story else f'<div class="handle">{HANDLE}</div><div class="swipe" style="color:{Y}">ARRASTA →</div>'}''', h=h)


def _agenda_evento_feed(e, dia, d, cat, nome):
    """Página de um evento no carrossel. A foto manda (nada por cima dela: a data desceu pra junto do texto em 31/12, porque
    cobria a arte do cartaz) e o texto fica ancorado embaixo, sem o vazio que sobrava quando o evento tinha pouca informação."""
    img, cheia = e.get("img"), e.get("cheia")
    linhas = 1 + (len(nome) > 22) + bool(e.get("por_que_ir")) + (len(e.get("por_que_ir") or "") > 58) + bool(e.get("onde")) + bool(e.get("preco"))
    A = {1: 1060, 2: 1020, 3: 980, 4: 930, 5: 880}.get(linhas, 830)
    if img:
        # cartaz de story (em pé) ganha largura e corta só em cima e embaixo; cartaz deitado aparece inteiro; as bordas se dissolvem
        frente = (f'<img src="{esc(img)}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:50% 40%">' if cheia else
                  f'<img src="{esc(img)}" onload="if(this.naturalWidth>this.naturalHeight*1.25)this.style.objectFit=\'contain\'" style="position:absolute;top:0;left:50%;transform:translateX(-50%);height:{A}px;width:auto;'
                  f'min-width:800px;max-width:1080px;object-fit:cover;object-position:50% 35%;-webkit-mask-image:linear-gradient(90deg,transparent,#000 7%,#000 93%,transparent)">')
        foto = (f'<div class="abs" style="left:0;top:0;width:1080px;height:{A}px;overflow:hidden">'
                f'<div style="position:absolute;inset:-60px;background:url(\'{esc(img)}\') center/cover;filter:blur(34px) brightness(.55) saturate(1.2)"></div>{frente}</div>'
                f'<div class="abs" style="left:0;right:0;top:{A - 330}px;height:334px;background:linear-gradient(180deg,rgba(17,17,17,0),rgba(17,17,17,.8) 62%,{K})"></div>')
    else:
        foto = (f'<div class="abs" style="left:0;top:0;width:1080px;height:{A}px;background:radial-gradient(90% 90% at 50% 40%,#3a300c,{K});'
                f'display:flex;align-items:center;justify-content:center">{guizo(220, Y)}</div>')
    quando = f"{dia.split('-')[0]}, {d.day}/{d.month}" if d else dia
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>
      {foto}
      <div class="abs" data-fit="min|560" style="left:56px;right:56px;bottom:106px">
        <div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap">
          <span class="tag" style="background:{Y};color:{K};font-size:32px">{esc(quando)}</span>
          {f'<span style="font-weight:900;font-size:60px;color:{Y};letter-spacing:-2px;line-height:1;text-shadow:0 2px 12px rgba(0,0,0,.6)">{esc(e["hora"])}</span>' if e.get("hora") else ''}
          <span class="tag" style="background:rgba(17,17,17,.72);color:#fff;font-size:26px">{EMO.get(cat, "✨")} {esc(cat)}</span>
        </div>
        <h1 style="font-size:{fs(nome, [(22, 92), (36, 76), (999, 62)])}px;line-height:1.02;letter-spacing:-2px;margin-top:20px">{esc(nome)}</h1>
        {f'<div style="font-weight:600;font-size:34px;color:#dcdcdc;margin-top:14px;line-height:1.3">{esc(e["por_que_ir"])}</div>' if e.get("por_que_ir") else ''}
        {f'<div style="font-weight:800;font-size:36px;margin-top:18px;color:{Y}">📍 {esc(e["onde"])}</div>' if e.get("onde") else ''}
        {f'<div style="font-weight:800;font-size:34px;margin-top:8px;color:#fff">🎟 {esc(e["preco"])}</div>' if e.get("preco") else ''}
      </div>
      <div class="handle">{HANDLE}</div><div class="swipe" style="color:{Y}">ARRASTA →</div>
      {f'<div class="credit" style="bottom:20px">{esc(e.get("credito", ""))}</div>' if img and e.get("credito") else ''}''')


def agenda_evento(e, i, total, h=1350):
    """Um evento por slide, sem moldura: o banner/foto do evento ocupa a parte de cima de ponta a ponta (inteiro, sobre ele
    mesmo desfocado) e se dissolve no preto, onde entram horário, nome, frase e local."""
    d = _data(e)
    dia1 = DIAS_LONGO[d.weekday()] if d else (e.get("dia") or "EM CARTAZ").upper()
    dia2 = f"{d.day:02d} DE {MESES[d.month]}" if d else ""
    img = e.get("img")
    cat = (e.get("categoria") or "ROLÊ").upper()
    nome = e.get("nome", "")
    story = h == 1920
    if not story:
        return _agenda_evento_feed(e, dia1, d, cat, nome)
    A = 1240 if story else 790  # altura da área da foto (story: foto maior)
    T = 230 if story else 50  # story: abaixo da barra do Instagram
    if img:
        foto = (f'<div class="abs" style="left:0;top:0;width:1080px;height:{A}px;overflow:hidden">'
                f'<div style="position:absolute;inset:-60px;background:url(\'{esc(img)}\') center/cover;filter:blur(34px) brightness(.55) saturate(1.2)"></div>'
                f'<img src="{esc(img)}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:{"cover" if e.get("cheia") else "contain"}"></div>'
                f'<div class="abs" style="left:0;right:0;top:0;height:{460 if story else 210}px;background:linear-gradient(180deg,rgba(0,0,0,.78),rgba(0,0,0,0))"></div>'
                f'<div class="abs" style="left:0;right:0;top:{A - 230}px;height:234px;background:linear-gradient(180deg,rgba(17,17,17,0),{K})"></div>')
    else:
        foto = (f'<div class="abs" style="left:0;top:0;width:1080px;height:{A}px;background:radial-gradient(90% 90% at 50% 40%,#3a300c,{K});'
                f'display:flex;align-items:center;justify-content:center">{guizo(220, Y)}</div>')
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>
      {foto}
      <div class="abs" style="left:{36 if img and not e.get("cheia") else 56}px;top:{T - (14 if img and not e.get("cheia") else 0)}px;text-shadow:0 2px 12px rgba(0,0,0,.7){";background:rgba(17,17,17,.86);border-radius:18px;padding:14px 24px 16px 20px" if img and not e.get("cheia") else ""}"><div style="font-weight:900;font-size:58px;letter-spacing:-2px">{esc(dia1)}</div>
        <div style="font-weight:700;font-size:28px;letter-spacing:6px;color:#e6e6e6;margin-top:4px">{esc(dia2)}</div></div>
      <div class="abs" style="right:56px;top:{T + 14}px;font-weight:800;font-size:28px;color:#ddd;text-shadow:0 2px 10px rgba(0,0,0,.7)">{i}/{total}</div>
      <div class="abs" data-fit="max|{1640 if story else 1262}" style="left:56px;right:56px;top:{A - 40}px">
        <div style="display:flex;align-items:center;gap:18px">
          <span class="tag" style="background:{Y};color:{K};font-size:26px">{EMO.get(cat, "✨")} {esc(cat)}</span>
          {f'<span style="font-weight:900;font-size:60px;color:{Y};letter-spacing:-2px;line-height:1">{esc(e["hora"])}</span>' if e.get("hora") else ''}
        </div>
        <h1 style="font-size:{int(fs(nome, [(22, 84), (36, 70), (999, 58)]) * (1.15 if story else 1))}px;line-height:1.02;letter-spacing:-2px;margin-top:20px">{esc(nome)}</h1>
        {f'<div style="font-weight:600;font-size:32px;color:#d8d8d8;margin-top:16px;line-height:1.3">{esc(e["por_que_ir"])}</div>' if e.get("por_que_ir") else ''}
        {f'<div style="font-weight:800;font-size:34px;margin-top:22px;color:{Y}">📍 {esc(e["onde"])}</div>' if e.get("onde") else ''}
        {f'<div style="font-weight:800;font-size:30px;margin-top:10px;color:#eee">🎟 {esc(e["preco"])}</div>' if e.get("preco") else ''}
      </div>
      <div class="abs" style="left:56px;right:56px;bottom:{230 if story else 40}px;display:flex;justify-content:space-between;font-weight:700;font-size:22px;letter-spacing:3px;color:#8a8a8a">
        <span>{HANDLE}</span><span>{"TOCA PRO PRÓXIMO →" if story else "MAIS INFOS NA LEGENDA"}</span></div>
      {f'<div class="credit" style="top:{A - 30}px">{esc(e.get("credito", ""))}</div>' if img and e.get("credito") else ''}''', h=h)


# ---------------------------------------------------------------- lista da semana ("5 pastéis pra conhecer em Cascavel")
def lista_capa(titulo, subtitulo, lugares, h=1350):
    o = 0 if h == 1350 else 200
    trio = (lugares + [{}, {}, {}])[:3]
    pol = (_polaroid(trio[0].get("img"), 60, 560 + o, 300, 360, -8, trio[0].get("nome", "")) +
           _polaroid(trio[2].get("img"), 720, 540 + o, 300, 360, 7, trio[2].get("nome", "")) +
           _polaroid(trio[1].get("img"), 370, 590 + o, 340, 410, -1, trio[1].get("nome", "")))
    return page(f'''<div class="abs" style="inset:0;background:{Y}"></div>{texture(titulo, 1080, h, tone="light")}
      <div class="abs" style="left:56px;top:{56 + o}px">{seal(size=40)}</div>
      <div class="abs" style="right:56px;top:{60 + o}px;background:{K};color:{Y};border-radius:50px;padding:12px 26px;font-weight:900;font-size:28px;letter-spacing:3px">LISTA</div>
      <div class="abs" style="left:56px;right:56px;top:{170 + o}px"><h1 style="font-size:{fs(titulo, [(26, 110), (40, 92), (999, 76)])}px;color:{K}">{esc(titulo)}</h1>
      {f'<div style="font-weight:700;font-size:34px;color:{K};margin-top:14px">{esc(subtitulo)}</div>' if subtitulo else ''}</div>
      {pol}
      <div class="abs" style="right:-30px;bottom:{-10 if h == 1350 else 180}px">{mascot("mascote_apontando", 300)}</div>
      {'' if h == 1920 else f'<div class="abs" style="left:56px;bottom:52px;font-weight:900;font-size:30px;letter-spacing:3px;color:{K}">ARRASTA →</div>'}''', h=h)


def lista_item(x, n, total):
    img = x.get("img")
    foto = (f'<div style="position:absolute;inset:-40px;background:url(\'{esc(img)}\') center/cover;filter:blur(26px) brightness(.55)"></div>'
            f'<img src="{esc(img)}" style="position:relative;width:100%;height:100%;object-fit:contain">' if img else
            f'<div style="width:100%;height:100%;background:{Y};display:flex;align-items:center;justify-content:center">{guizo(170, K)}</div>')
    nome = x.get("nome", "")
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{texture(nome + "lista")}
      <div class="abs" style="left:40px;top:10px;font-weight:900;font-size:240px;letter-spacing:-12px;color:{Y};line-height:1">{n}</div>
      <div class="abs" style="right:56px;top:70px;font-weight:800;font-size:28px;color:#777">{n}/{total}</div>
      <div class="abs" style="left:56px;right:56px;top:270px;height:620px;border-radius:24px;overflow:hidden;box-shadow:0 30px 70px rgba(0,0,0,.6)">{foto}</div>
      <div class="abs" style="left:56px;right:56px;top:920px">
        <h1 style="font-size:{fs(nome, [(18, 84), (30, 68), (999, 56)])}px">{esc(nome)}</h1>
        {f'<div style="font-weight:800;font-size:34px;color:{Y};margin-top:12px">📍 {esc(x["bairro"])}</div>' if x.get("bairro") else ''}
        {f'<div style="font-weight:600;font-size:32px;color:#d0d0d0;margin-top:14px;line-height:1.3">{esc(x["porque"])}</div>' if x.get("porque") else ''}
      </div>
      <div class="abs" style="left:56px;right:56px;bottom:44px;display:flex;justify-content:space-between;font-weight:700;font-size:26px;color:#9a9a9a">
        <span>{esc("@" + x["perfil"].lstrip("@")) if x.get("perfil") else HANDLE}</span><span style="color:{Y};letter-spacing:3px">PRÓXIMO →</span></div>''')


def lista_fim():
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{texture("lista-fim")}
      <div class="abs" style="left:0;right:0;top:170px;display:flex;justify-content:center">{mascot("mascote_festa", 440)}</div>
      <h1 class="abs" style="left:56px;right:56px;top:760px;text-align:center;font-size:96px">faltou algum?<br><span style="color:{Y}">comenta aí</span> 👇</h1>
      <div class="abs" style="left:56px;right:56px;top:1040px;text-align:center;font-weight:700;font-size:38px;color:#ddd">salva e manda pra quem vai com você<br>segue o {HANDLE}</div>''')


# ---------------------------------------------------------------- ranking (combustível, preços)
def ranking(titulo, subtitulo, linhas, rodape="", h=1350, swipe=False):
    """Slide de ranking: posição, nome, endereço e o valor em destaque (ex.: 5 postos com a gasolina mais barata).
    linhas = [{"nome", "info", "valor"}]."""
    st = h != 1350
    tem = any("destaque" in x for x in linhas)  # sem marcação, o destaque é o 1º (ranking); com, é a linha marcada (ex.: dia mais chuvoso)
    topo = [bool(x.get("destaque")) if tem else n == 0 for n, x in enumerate(linhas)]
    itens = "".join(
        f'''<div style="display:flex;align-items:center;gap:26px;padding:22px 0;border-bottom:2px solid rgba(17,17,17,.12)">
          <div style="width:74px;height:74px;border-radius:50%;background:{Y if topo[i] else K};color:{K if topo[i] else Y};display:flex;align-items:center;
               justify-content:center;font-weight:900;font-size:{24 if x.get("marca") else 40}px;flex:none;{'box-shadow:0 0 0 4px ' + K if topo[i] else ''}">{esc(x.get("marca") or i + 1)}</div>
          <div style="flex:1;min-width:0">
            <div style="font-weight:800;font-size:40px;line-height:1.1;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{esc(x["nome"])}</div>
            <div style="font-weight:500;font-size:28px;color:#555;margin-top:6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{esc(x.get("info", ""))}</div>
          </div>
          <div style="font-weight:900;font-size:52px;letter-spacing:-1px;flex:none;{'background:' + Y + ';padding:2px 12px;border-radius:10px' if topo[i] else ''}">{esc(x["valor"])}</div>
        </div>''' for i, x in enumerate(linhas))
    return page(f'''<div class="abs" style="inset:0;background:{P}"></div>
      <div class="abs" style="left:56px;top:{56 if not st else 220}px">{seal()}</div>
      <div class="abs" data-fit="max|{1230 if not st else 1650}" style="left:56px;right:56px;top:{200 if not st else 380}px;color:{K}">
        <div style="font-weight:900;font-size:76px;line-height:1.0;letter-spacing:-3px">{titulo}</div>
        <div style="font-weight:600;font-size:34px;color:#444;margin:18px 0 20px">{esc(subtitulo)}</div>
        {itens}
      </div>
      {f'<div class="abs" style="left:56px;right:56px;bottom:400px;background:{K};color:#fff;border-radius:28px;padding:30px 40px;font-weight:800;font-size:44px">Manda no grupo da família <span style="color:{Y}">📲</span></div>' if st else ''}
      <div class="abs" style="left:56px;right:{320 if swipe else 56}px;bottom:{44 if not st else 260}px;font-weight:500;font-size:19px;color:#777">{esc(rodape)}</div>
      {'<div class="swipe" style="color:' + K + '">ARRASTA →</div>' if swipe else ''}''', h=h)


# ---------------------------------------------------------------- slides com foto (o que se sabe / serviço)
def _chips(itens, bg=K, fg="#fff"):
    return "".join(f'<span style="display:inline-block;background:{bg};color:{fg};font-weight:800;font-size:26px;padding:8px 18px;'
                   f'border-radius:40px;margin:0 10px 10px 0">📍 {esc(b)}</span>' for b in itens)


def _fonte_limpa(t) -> str:
    """ "radar guizo (perfil fishmebarcascavel)" é nome interno: quem lê vê só o perfil."""
    t = str(t or "")
    if "radar guizo" not in t.lower():
        return t
    m = re.search(r"(?:@|perfil\s+)([a-z0-9._]{4,30})", t, re.I)
    return f"perfil @{m.group(1)}" if m else ""


CRESCE = '''<script>document.fonts.ready.then(()=>{const e=document.querySelector('[data-cresce]');if(!e)return;const p=e.parentElement;let z=1;while(z<+(e.dataset.cresce||1.3)&&p.getBoundingClientRect().bottom<1170){z+=.02;e.style.zoom=z}while(z>.6&&p.getBoundingClientRect().bottom>1200){z-=.02;e.style.zoom=z}})</script>'''


def _fone(html_: str) -> str:
    """Telefone nunca quebra no meio da linha."""
    return re.sub(r"0800[ \d]{6,12}\d|\(\d{2}\) ?\d{4,5}-?\d{4}", lambda m: f'<span style="white-space:nowrap">{m.group(0)}</span>', html_)


def _cartoes(d) -> list:
    """Cartões do slide 2: [(título, texto)]. A IA manda prontos; se não mandou, o texto vira cartões, uma ideia em cada."""
    c = [(str(x.get("titulo", "")).strip(), str(x.get("texto", "")).strip()) for x in (d.get("cartoes") or []) if isinstance(x, dict)]
    c = [(t, x) for t, x in c if x and len(t) <= 34 and len(x) <= 150]
    if len(c) >= 2:
        return c[:4]
    frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+(?=[A-ZÀ-Ú0-9])", (d.get("slide2_texto") or "").strip()) if f.strip()]
    juntas = []
    for f in frases:  # pergunta fica com a resposta ("Sem água? Liga pra Sanepar")
        if juntas and juntas[-1].endswith("?"):
            juntas[-1] += " " + f
        else:
            juntas.append(f)
    while len(juntas) > 4:  # junta sempre o par vizinho mais curto
        k = min(range(len(juntas) - 1), key=lambda n: len(juntas[n]) + len(juntas[n + 1]))
        juntas[k:k + 2] = [juntas[k] + " " + juntas[k + 1]]
    return [("", f) for f in juntas]


def detail_foto(d, img=None, credit="", swipe=True):
    """2º slide: foto em cima e o que se sabe em cartões, no mesmo modelo dos posts feitos à mão (31/12: eles alcançam o dobro
    do automático, que tinha uma página clara com um bloco de texto)."""
    bairros = [b for b in (d.get("bairros") or []) if b][:6]
    nums = [n for n in (d.get("numeros") or []) if n.get("valor")][:3]
    foto, topo = "", 170
    if img:
        inteira = bool(d.get("slide2_inteira"))
        topo = 610 if inteira else 262
        if inteira:  # cartaz de divulgação: aparece inteiro, com ele mesmo desfocado no fundo
            foto = (f'<div class="abs" style="left:0;top:0;width:1080px;height:590px;overflow:hidden;background:{K}">'
                    f'<img class="abs" src="{esc(img)}" style="inset:-60px;width:1200px;height:710px;object-fit:cover;filter:blur(34px) brightness(.55)">'
                    f'<img class="abs" src="{esc(img)}" style="left:50%;top:24px;transform:translateX(-50%);height:540px;max-width:900px;object-fit:contain;border-radius:18px;box-shadow:0 20px 50px rgba(0,0,0,.5)"></div>')
        else:
            zoom = "transform:scale(1.5);transform-origin:50% 35%" if d.get("slide2_zoom") else ""
            foto = (f'<div class="abs" style="left:0;top:0;width:1080px;height:430px;overflow:hidden"><img style="width:1080px;height:430px;object-fit:cover;object-position:{esc(d.get("foco") or "50% 40%")};{zoom}" src="{esc(img)}"></div>'
                    f'<div class="abs" style="left:0;right:0;top:0;height:434px;background:linear-gradient(180deg,rgba(17,17,17,.3),rgba(17,17,17,.5) 45%,{K})"></div>')
    caixa = f"background:#1c1c1c;border-left:8px solid {Y};border-radius:14px"
    numeros = "".join(f'''<div style="flex:1;background:#1c1c1c;border-radius:14px;padding:18px 22px">
        <div style="font-weight:800;font-size:22px;letter-spacing:1px;color:#bbb">{esc(n.get("rotulo", ""))}</div>
        <div style="font-weight:900;font-size:50px;line-height:1.05;margin-top:4px;color:{Y}">{esc(n["valor"])}</div></div>''' for n in nums)
    ficha = ""
    if d.get("tipo") == "EVENTO":  # quem salva o post quer bater o olho e achar dia, lugar e ingresso
        ing = next((l.split("🎟", 1)[1].strip(" \ufe0f") for l in str(d.get("legenda", "")).split("\n") if "🎟" in l), "")
        if not ing:  # a legenda disse o preço sem o 🎟 ("Quanto: R$ 70")
            m = re.search(r"(?im)^(?:quanto|entrada|ingresso|valor)[^:\n]*:\s*(.+)$", str(d.get("legenda", ""))) or re.search(r"(R\$ ?\d+(?:,\d\d)?)", str(d.get("legenda", "")))
            ing = m.group(1).strip() if m else ""
        linhas = [("Quando", d.get("quando")), ("Onde", d.get("onde")), ("Entrada", ing if len(ing) <= 90 else "")]
        ficha = "".join(f'<div style="display:flex;align-items:center;gap:28px;padding:16px 0;border-bottom:2px solid #2a2a2a"><div style="width:215px;flex:none;font-weight:900;font-size:46px;letter-spacing:-2px;color:{Y};line-height:1">{i}</div>'
                        f'<div style="font-weight:800;font-size:36px;line-height:1.2;color:#fff">{esc(v)}</div></div>' for i, v in linhas if v)
    cartoes = _cartoes(d)
    if ficha:  # a ficha já ocupa o espaço: ficam os 2 cartões principais
        cartoes = cartoes[:2]
    corpo = "".join(f'<div style="{caixa};padding:24px 28px;margin-top:22px">'
                    + (f'<div style="font-weight:900;font-size:42px;color:{Y};line-height:1.1;margin-bottom:8px">{esc(t)}</div>' if t else "")
                    + f'<div style="font-weight:700;font-size:35px;line-height:1.35;color:#eee;text-wrap:pretty">{_fone(esc(x))}</div></div>' for t, x in cartoes)
    titulo = f'Como vai <span style="color:{Y}">ser</span>' if d.get("tipo") in ("EVENTO", "NOVIDADE") else (d.get("slide2_titulo") or f'O que se <span style="color:{Y}">sabe</span>')
    fonte = _fonte_limpa(d.get("fonte_principal"))
    return page(f'''<div class="abs" style="inset:0;background:radial-gradient(120% 70% at 100% 100%,#2b2410,{K} 60%)"></div>{foto}
      <div class="abs" style="left:56px;top:50px">{seal()}</div>
      <div class="abs" style="left:56px;right:56px;top:{topo}px;color:#fff">
        <h1 style="font-size:84px;letter-spacing:-3px">{titulo}</h1>
        <div data-cresce="{1.55 if len(cartoes) <= 2 and not ficha else 1.3}">{f'<div style="margin-top:22px">{_chips(bairros, "#2a2a2a")}</div>' if bairros else ''}
        {f'<div style="display:flex;gap:16px;margin-top:{10 if bairros else 24}px">{numeros}</div>' if nums else ''}
        {ficha}{corpo}</div>
      </div>
      <div class="abs" style="left:56px;bottom:56px;font-weight:600;font-size:20px;color:#999;max-width:620px">{esc("Fonte: " + fonte) if fonte else ""}</div>
      {f'<div class="credit" style="bottom:14px">{esc(credit)}</div>' if (img and credit) else ''}
      {'<div class="swipe" style="color:' + Y + '">ARRASTA →</div>' if swipe else ''}{CRESCE}''')


def servico(d, img=None, credit="", swipe=True):
    """3º slide: o que fazer / quem chamar. É o que transforma a notícia em algo útil (e que a pessoa salva)."""
    itens = [i for i in (d.get("servico") or []) if i][:4]
    titulo = d.get("servico_titulo") or "O que fazer"
    fundo = (f'<img class="abs" src="{esc(img)}" style="inset:0;width:100%;height:100%;object-fit:cover;filter:brightness(.38) saturate(1.1)">'
             f'<div class="abs" style="inset:0;background:linear-gradient(180deg,rgba(17,17,17,.35),rgba(17,17,17,.9) 45%)"></div>') if img else texture(titulo + "srv")
    lista = "".join(f'''<div style="display:flex;gap:26px;align-items:center;margin-top:24px;background:rgba(28,28,28,.94);border-radius:14px;padding:26px 28px">
        <div style="flex:none;width:62px;height:62px;border-radius:50%;background:{Y};color:{K};font-weight:900;font-size:34px;
             display:flex;align-items:center;justify-content:center">{k + 1}</div>
        <div style="font-weight:700;font-size:39px;line-height:1.28;color:#fff;text-wrap:pretty">{_fone(esc(x))}</div></div>''' for k, x in enumerate(itens))
    return page(f'''<div class="abs" style="inset:0;background:{K}"></div>{fundo}
      <div class="abs" style="left:56px;top:50px">{seal()}</div>
      <div class="abs" style="left:56px;right:56px;top:220px">
        <h1 style="font-size:{88 if len(titulo) < 22 else 72}px;letter-spacing:-3px">{esc(titulo)}</h1>
        <div data-cresce="1.45" style="margin-top:14px">{lista}</div>
      </div>
      {f'<div class="credit" style="bottom:14px">{esc(credit)}</div>' if (img and credit) else ''}
      {'<div class="swipe" style="color:' + Y + '">ARRASTA →</div>' if swipe else ''}{CRESCE}''')


# ---------------------------------------------------------------- lista v2 (foto grande + logo do lugar)
def _logo(src, size, borda=6):
    if not src:
        return f'<div style="width:{size}px;height:{size}px;border-radius:50%;background:{Y};border:{borda}px solid #fff;flex:none"></div>'
    return (f'<img src="{esc(src)}" style="width:{size}px;height:{size}px;border-radius:50%;object-fit:cover;background:#fff;'
            f'border:{borda}px solid #fff;box-shadow:0 8px 24px rgba(0,0,0,.45);flex:none">')


def _cartao(x, w, hgt):
    foto = (f'<img src="{esc(x.get("foto"))}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover">' if x.get("foto")
            else f'<div style="position:absolute;inset:0;background:#2a2a2a"></div>')
    return f'''<div style="position:relative;width:{w}px;height:{hgt}px;border-radius:30px;overflow:hidden;box-shadow:0 18px 40px rgba(0,0,0,.35);border:4px solid rgba(255,255,255,.85)">
      {foto}<div style="position:absolute;left:0;right:0;bottom:0;height:62%;background:linear-gradient(180deg,rgba(0,0,0,0),rgba(0,0,0,.88))"></div>
      <div style="position:absolute;left:20px;right:18px;bottom:18px;display:flex;align-items:center;gap:14px">
        {_logo(x.get("logo"), 86, 4)}
        <div style="min-width:0"><div style="font-weight:900;font-size:33px;line-height:1.02;color:#fff">{esc(x.get("nome", ""))}</div>
        <div style="font-weight:600;font-size:22px;color:{Y};margin-top:6px">📍 {esc(x.get("bairro", ""))}</div></div>
      </div></div>'''


def lista_capa2(titulo, subtitulo, lugares, h=1350, credito="Imagem ilustrativa"):
    """Capa da lista: título grande com destaque, grade 2x2 de fotos bonitas com a logo e o nome de cada lugar."""
    st = h != 1350
    ls = (lugares + [{}] * 4)[:4]
    w, ch = 470, (420 if st else 372)
    t = esc(titulo)
    t = re.sub(r"(Cascavel)", rf'<span style="display:inline-block;background:#fff;color:{K};padding:2px 22px 6px;border-radius:14px;transform:rotate(-2deg);box-shadow:0 8px 0 {K}">📍 \1</span>', t)
    return page(f'''<div class="abs" style="inset:0;background:radial-gradient(90% 60% at 50% 0%,#FFE36B,{Y} 45%,#F2A900)"></div>{texture(titulo, 1080, h, tone="light")}
      <div class="abs" style="left:0;right:0;top:{48 if not st else 200}px;display:flex;justify-content:center">{seal()}</div>
      <div class="abs" style="left:50px;right:50px;top:{140 if not st else 310}px;text-align:center;color:{K}">
        <div style="font-weight:900;font-size:{80 if not st else 100}px;line-height:1.02;letter-spacing:-3px">{t}</div>
        <div style="font-weight:700;font-size:{32 if not st else 40}px;margin-top:22px">{esc(subtitulo)} 🔖</div>
      </div>
      <div class="abs" style="left:{(1080 - 2 * w - 26) // 2}px;top:{452 if not st else 700}px;display:grid;grid-template-columns:{w}px {w}px;gap:26px">
        {"".join(_cartao(x, w, ch) for x in ls)}
      </div>
      {mascot("mascote_apontando", 210, f"position:absolute;left:10px;bottom:{-6 if not st else 150}px") if st else ''}
      <div class="abs" style="right:50px;bottom:{34 if not st else 230}px;background:{K};color:#fff;border-radius:60px;padding:16px 30px;font-weight:800;font-size:{28 if not st else 38}px">
        {'Arrasta pra ver cada um →' if not st else 'Salva e manda pra quem vai com você'}</div>
      <div class="abs" style="left:24px;bottom:12px;font-weight:500;font-size:11px;color:rgba(0,0,0,.35)">{esc(credito)}</div>''', h=h)


def lista_item2(x, n, total, credito="Imagem ilustrativa"):
    """Um lugar por slide: foto ocupando tudo, logo grande, nome, por que ir e onde."""
    foto = (f'<img class="abs" src="{esc(x.get("foto"))}" style="inset:0;width:100%;height:100%;object-fit:cover">' if x.get("foto")
            else f'<div class="abs" style="inset:0;background:#222"></div>')
    perfil = ("@" + x["perfil"].lstrip("@")) if x.get("perfil") else ""
    return page(f'''{foto}
      <div class="abs" style="left:0;right:0;top:0;height:300px;background:linear-gradient(180deg,rgba(0,0,0,.55),rgba(0,0,0,0))"></div>
      <div class="abs" style="left:0;right:0;bottom:0;height:780px;background:linear-gradient(180deg,rgba(0,0,0,0),rgba(0,0,0,.92) 55%)"></div>
      <div class="abs" style="left:50px;top:46px">{seal()}</div>
      <div class="abs" style="right:50px;top:52px;background:{Y};color:{K};font-weight:900;font-size:34px;border-radius:40px;padding:10px 26px">{n}/{total}</div>
      <div class="abs" data-fit="max|1290" style="left:56px;right:56px;bottom:90px">
        <div style="display:flex;align-items:center;gap:26px">{_logo(x.get("logo"), 150, 6)}
          <div><h1 style="font-size:{fs(x.get("nome", ""), [(16, 92), (24, 78), (999, 64)])}px">{esc(x.get("nome", ""))}</h1>
          <div style="font-weight:700;font-size:30px;color:{Y};margin-top:10px">{esc(perfil)}</div></div></div>
        <div style="font-weight:600;font-size:40px;line-height:1.3;color:#eee;margin-top:30px">{esc(x.get("porque", ""))}</div>
        <div style="font-weight:800;font-size:34px;margin-top:22px">📍 {esc(x.get("bairro", ""))}</div>
      </div>
      <div class="credit" style="bottom:14px">{esc(credito)}</div>
      <div class="swipe" style="color:{Y};bottom:34px">{'ARRASTA →' if n < total else ''}</div>''')
