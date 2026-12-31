"""Reels verticais (1080x1920) do guizo a partir de um post já publicado.

Fundo: foto da matéria com zoom lento (ou fundo listrado da marca).
Camadas animadas: selo, título, explicação e "segue o guizo".
Áudio: trilha synthwave própria (music.py) e, quando fizer sentido, narração com voz neural grátis (edge-tts).
"""
import asyncio
import html
import json
import random
import re
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

from music import make_track

ROOT = Path(__file__).resolve().parent.parent
W, H, FPS = 1080, 1920, 30
VOZES = ["pt-BR-AntonioNeural", "pt-BR-FranciscaNeural", "pt-BR-ThalitaMultilingualNeural"]

def _layers(d, tmp):
    from art import css, guizo, seal, mark, esc, fs, HANDLE, Y, K, R
    base = css(W, H).replace(f"background:{K}", "background:transparent")
    selo = esc(d.get("selo", "NOVIDADE"))
    cor_selo = R if d.get("tipo") == "ALERTA" else Y
    txt_selo = "#fff" if d.get("tipo") == "ALERTA" else K
    info = " · ".join(x for x in [d.get("onde"), d.get("quando")] if x)
    pages = {
        "hud": f'''<div class="abs" style="left:56px;top:90px">{seal(size=46)}</div>
                  {f'<div class="credit" style="top:110px;right:30px;font-size:15px">{esc(d["credit"])}</div>' if d.get("credit") else ""}
                  <div class="abs" style="left:56px;bottom:70px;font-weight:700;font-size:30px;opacity:.85">{HANDLE}</div>''',
        "title": f'''<div class="abs" style="left:60px;right:60px;bottom:360px"><span class="tag" style="background:{cor_selo};color:{txt_selo};font-size:32px">{selo}</span>
                   <h1 style="font-size:{fs(d["titulo"], [(34, 132), (56, 112), (999, 94)])}px;margin-top:30px;text-shadow:0 4px 18px rgba(0,0,0,.5)">{mark(d["titulo"])}</h1>
                   {f'<div style="font-weight:700;font-size:40px;margin-top:26px">📍 {esc(info)}</div>' if info else ""}</div>''',
        "text": f'''<div class="abs box" style="left:56px;right:56px;bottom:330px;background:rgba(17,17,17,.88)">
                   <div style="font-weight:600;font-size:46px;line-height:1.42">{esc(d.get("texto", ""))}</div></div>''',
        "cta": f'''<div class="abs" style="inset:0;background:rgba(17,17,17,.82)"></div>
                  <div class="abs" style="left:0;right:0;top:520px;display:flex;justify-content:center">{guizo(190)}</div>
                  <h1 class="abs" style="left:60px;right:60px;top:880px;text-align:center;font-size:110px">segue o <span style="color:{Y}">guizo</span></h1>
                  <div class="abs" style="left:60px;right:60px;top:1040px;text-align:center;font-weight:700;font-size:44px;color:#ddd">tudo o que acontece em Cascavel</div>''',
    }
    out = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H})
        for name, body in pages.items():
            f = tmp / f"{name}.html"
            f.write_text(f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{base}</style></head><body>{body}</body></html>", encoding="utf-8")
            pg.goto(f.as_uri())
            pg.wait_for_timeout(300)
            out[name] = tmp / f"{name}.png"
            pg.screenshot(path=str(out[name]), omit_background=True)
        bgf = tmp / "bg.html"
        inner = (f'<img src="{html.escape(d["img"])}" style="width:100%;height:100%;object-fit:cover">' if d.get("img")
                 else f'<div style="width:100%;height:100%;background:repeating-linear-gradient(-45deg,#1a1a1a 0 60px,#111 60px 120px)"></div>')
        bgf.write_text(f"<html><body style='margin:0;width:{W}px;height:{H}px;overflow:hidden;background:#111'>{inner}"
                       f"<div style='position:absolute;inset:0;background:linear-gradient(180deg,rgba(0,0,0,.5),rgba(0,0,0,.05) 28%,rgba(0,0,0,.2) 52%,rgba(0,0,0,.92))'></div></body></html>", encoding="utf-8")
        pg2 = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=2)
        pg2.goto(bgf.as_uri())
        try:
            pg2.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        pg2.wait_for_timeout(400)
        out["bg"] = tmp / "bg.png"
        pg2.screenshot(path=str(out["bg"]))
        b.close()
    return out


async def _tts(text, voice, path):
    import edge_tts
    await edge_tts.Communicate(text, voice, rate="+8%").save(str(path))


def _dur(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def make_reel(d: dict, out: Path, narrar: bool, seed: int) -> Path:
    """d: titulo, tag, fonte, img, credit, rotulo, valor, texto, roteiro."""
    rnd = random.Random(seed)
    d = dict(d, seed=seed)
    tmp = out.parent / (out.stem + "_tmp")
    tmp.mkdir(parents=True, exist_ok=True)

    voice = None
    if narrar and d.get("roteiro"):
        try:
            voice = tmp / "voz.mp3"
            asyncio.run(_tts(d["roteiro"], rnd.choice(VOZES), voice))
        except Exception as e:  # sem voz, segue só com música
            print("[narração indisponível]", e)
            voice = None
    vd = _dur(voice) if voice else 0
    D = max(16.0, min(45.0, vd + 4.0)) if voice else rnd.choice([15.0, 17.0, 19.0])

    L = _layers(d, tmp)
    music = make_track(tmp / "musica.wav", D + 0.5, seed)

    # linha do tempo das camadas
    has_dat = False
    t_title = (0.5, D * (0.42 if has_dat else 0.5))
    t_dat = (t_title[1], D * 0.66) if has_dat else None
    t_text = ((t_dat or t_title)[1], D - 3.2)
    t_cta = (D - 3.2, D)
    seq = [("title", t_title)] + ([("datum", t_dat)] if has_dat else []) + [("text", t_text), ("cta", t_cta)]

    inputs = ["-loop", "1", "-t", f"{D}", "-i", str(L["bg"]), "-loop", "1", "-t", f"{D}", "-i", str(L["hud"])]
    for name, _ in seq:
        inputs += ["-loop", "1", "-t", f"{D}", "-i", str(L[name])]
    inputs += ["-i", str(music)]
    if voice:
        inputs += ["-i", str(voice)]

    zoom_dir = rnd.choice(["in", "out"])
    z = "min(1+0.0009*on,1.18)" if zoom_dir == "in" else "max(1.18-0.0009*on,1)"
    fc = [f"[0:v]scale={W*2}:{H*2},zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(D*FPS)}:s={W}x{H}:fps={FPS},format=yuva420p[bg]",
          "[1:v]format=rgba,fade=in:st=0:d=0.5:alpha=1[hud]",
          "[bg][hud]overlay=0:0[v0]"]
    last = "v0"
    for i, (name, (a, b)) in enumerate(seq):
        idx = i + 2
        fc.append(f"[{idx}:v]format=rgba,fade=in:st={a:.2f}:d=0.35:alpha=1,fade=out:st={b-0.35:.2f}:d=0.35:alpha=1[l{i}]")
        # entra subindo um pouco
        fc.append(f"[{last}][l{i}]overlay=x=0:y='if(lt(t,{a:.2f}+0.35),40*(1-(t-{a:.2f})/0.35),0)':enable='between(t,{a:.2f},{b:.2f})'[v{i+1}]")
        last = f"v{i+1}"
    mi = 2 + len(seq)
    if voice:
        fc.append(f"[{mi}:a]volume=0.22[m];[{mi+1}:a]adelay=500|500,volume=1.6[vz];[m][vz]amix=inputs=2:duration=first:dropout_transition=0[a]")
    else:
        fc.append(f"[{mi}:a]volume=0.9[a]")
    cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(fc), "-map", f"[{last}]", "-map", "[a]",
           "-t", f"{D}", "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True, capture_output=True)
    (tmp / "info.json").write_text(json.dumps({"duracao": D, "narrado": bool(voice), "zoom": zoom_dir}), encoding="utf-8")
    return out


# ---------------------------------------------------------------- reel de agenda (vários eventos)
EMO = {"SHOW": "🎤", "FESTA": "🎉", "TEATRO": "🎭", "FEIRA": "🛍", "GASTRONOMIA": "🍔", "ESPORTE": "⚽", "FAMÍLIA": "👨‍👩‍👧", "CULTURA": "🎨"}


def _agenda_frames(titulo, periodo, eventos, tmp):
    """Cada tela vira 2 camadas: fundo (foto que se mexe) e frente (textos que entram subindo), para o reel ter movimento."""
    from art import css, seal, esc, fs, texture, HANDLE, Y, K, guizo, _data, DIAS_CURTO
    base = css(W, H)
    n = len(eventos)
    pages = [(f'''<div class="abs" style="inset:0;background:{Y}"></div>{texture(periodo, W, H, tone="light")}
      <div class="abs" style="left:60px;top:140px">{seal(size=46)}</div>''',
              f'''<div class="abs" style="left:60px;top:430px;font-weight:800;font-size:40px;letter-spacing:4px;color:{K}">{esc(periodo.upper())}</div>
      <h1 class="abs" style="left:60px;right:60px;top:500px;font-size:{fs(titulo, [(14, 190), (24, 150), (999, 124)])}px;color:{K};line-height:.95">{esc(titulo)}</h1>
      <div class="abs" style="left:60px;right:60px;bottom:420px;background:{K};color:#fff;border-radius:26px;padding:34px 40px;font-weight:800;font-size:56px">
        {n} rolês em Cascavel 👇</div>''')]
    for i, e in enumerate(eventos):
        cat = (e.get("categoria") or "").upper()
        img = e.get("img")
        d = _data(e)
        dia = " · ".join(x for x in [f"{DIAS_CURTO[d.weekday()]} {d.day:02d}" if d else e.get("dia", ""), e.get("hora", "")] if x)
        foto = (f'<img class="abs" src="{esc(img)}" style="inset:-80px;width:calc(100% + 160px);height:calc(100% + 160px);object-fit:cover;filter:blur(40px) brightness(.5)">'
                f'<img class="abs" src="{esc(img)}" style="left:50%;top:330px;transform:translateX(-50%);max-width:960px;max-height:820px;border-radius:26px;box-shadow:0 30px 80px rgba(0,0,0,.6)">'
                if img else f'<div class="abs" style="inset:0;background:{K}"></div>{texture(e.get("nome", ""), W, H)}'
                            f'<div class="abs" style="left:0;right:0;top:420px;display:flex;justify-content:center">{guizo(300)}</div>')
        linhas = "".join(f'<div style="font-weight:700;font-size:44px;margin-top:14px">{ic} {esc(v)}</div>'
                         for ic, v in [("📍", e.get("onde")), ("🎟", e.get("preco"))] if v)
        fundo = f'''<div class="abs" style="inset:0;background:{K}"></div>{foto}
          <div class="abs" style="left:0;right:0;bottom:0;height:900px;background:linear-gradient(180deg,rgba(17,17,17,0),rgba(17,17,17,.92) 35%,#111)"></div>
          <div class="abs" style="left:60px;top:150px">{seal(size=40)}</div>
          <div class="abs" style="right:60px;top:165px;font-weight:800;font-size:40px;color:#fff;text-shadow:0 2px 8px #000">{i + 1}/{n}</div>
          <div class="abs" style="left:60px;bottom:110px;font-weight:700;font-size:30px;opacity:.8">{HANDLE}</div>'''
        frente = f'''<div class="abs" style="left:60px;right:60px;bottom:330px">
            <span class="tag" style="background:{Y};color:{K};font-size:32px">{EMO.get(cat, "✨")} {esc(cat or "ROLÊ")}</span>
            {f'<div style="font-weight:900;font-size:64px;color:{Y};margin-top:22px;letter-spacing:-1px">{esc(dia)}</div>' if dia else ''}
            <h1 style="font-size:{fs(e.get("nome", ""), [(18, 118), (32, 96), (999, 80)])}px;margin-top:14px">{esc(e.get("nome", ""))}</h1>
            {linhas}
          </div>'''
        pages.append((fundo, frente))
    pages.append((f'''<div class="abs" style="inset:0;background:{K}"></div>{texture("cta-agenda", W, H)}''',
                  f'''<div class="abs" style="left:0;right:0;top:480px;display:flex;justify-content:center">{guizo(190)}</div>
      <h1 class="abs" style="left:60px;right:60px;top:840px;text-align:center;font-size:104px">salva e marca<br>quem vai <span style="color:{Y}">com você</span></h1>
      <div class="abs" style="left:60px;right:60px;top:1150px;text-align:center;font-weight:700;font-size:42px;color:#ddd">segue o {HANDLE} pra saber tudo de Cascavel</div>'''))
    out = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H})
        for i, (fundo, frente) in enumerate(pages):
            par = []
            for nome, body, transp in (("bg", fundo, False), ("fg", frente, True)):
                extra = "html,body{background:transparent!important}" if transp else ""
                f = tmp / f"ag{i}_{nome}.html"
                f.write_text(f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{base}{extra}</style></head><body>{body}</body></html>", encoding="utf-8")
                pg.goto(f.as_uri())
                try:
                    pg.wait_for_load_state("networkidle", timeout=12000)
                except Exception:
                    pass
                pg.wait_for_timeout(300)
                png = tmp / f"ag{i}_{nome}.png"
                pg.screenshot(path=str(png), omit_background=transp)
                par.append(png)
            out.append(tuple(par))
        b.close()
    return out


def make_reel_agenda(titulo: str, periodo: str, eventos: list, out: Path, seed: int) -> Path:
    """Reel com vários eventos: o fundo (foto) dá zoom e desliza, os textos entram subindo a cada tela, transições entre telas."""
    tmp = out.parent / (out.stem + "_tmp")
    tmp.mkdir(parents=True, exist_ok=True)
    frames = _agenda_frames(titulo, periodo, eventos, tmp)
    durs = [2.4] + [3.2] * len(eventos) + [2.8]
    T = 0.4  # duração da transição
    total = sum(durs) - T * (len(durs) - 1)
    music = make_track(tmp / "musica.wav", total + 0.5, seed)
    rnd = random.Random(seed)
    inputs, fc = [], []
    for i, ((bg, fg), d) in enumerate(zip(frames, durs)):
        inputs += ["-loop", "1", "-t", f"{d}", "-i", str(bg), "-loop", "1", "-t", f"{d}", "-i", str(fg)]
        fr = int(d * FPS)
        # fundo: zoom lento + leve deslize lateral (cada tela para um lado)
        dx = rnd.choice(["-", "+"])
        fc.append(f"[{2*i}:v]scale={W*2}:{H*2},zoompan=z='min(1+0.0016*on,1.12)':x='iw/2-(iw/zoom/2){dx}on*0.6':y='ih/2-(ih/zoom/2)':d={fr}:s={W}x{H}:fps={FPS},setsar=1[b{i}]")
        # frente: textos entram subindo com fade
        if i == 0:  # capa: frase de impacto já aparece no 1º quadro (é a miniatura e o que segura quem está rolando)
            fc.append(f"[{2*i+1}:v]format=rgba,fps={FPS}[f{i}]")
            fc.append(f"[b{i}][f{i}]overlay=x=0:y=0:shortest=1,format=yuv420p,setsar=1[c{i}]")
        else:
            fc.append(f"[{2*i+1}:v]format=rgba,fps={FPS},fade=in:st=0.2:d=0.45:alpha=1[f{i}]")
            fc.append(f"[b{i}][f{i}]overlay=x=0:y='max(0,160-360*max(t-0.2,0))':shortest=1,format=yuv420p,setsar=1[c{i}]")
    last, t = "c0", durs[0]
    trans = ["slideleft", "smoothup", "smoothleft", "circleopen", "slideup", "wipeleft"]
    for i in range(1, len(frames)):
        off = t - T
        fc.append(f"[{last}][c{i}]xfade=transition={trans[i % len(trans)]}:duration={T}:offset={off:.2f}[x{i}]")
        last, t = f"x{i}", off + durs[i]
    inputs += ["-i", str(music)]
    fc.append(f"[{2*len(frames)}:a]volume=0.9,afade=out:st={total - 1.2:.2f}:d=1.2[a]")
    cmd = ["ffmpeg", "-y", *inputs, "-filter_complex", ";".join(fc), "-map", f"[{last}]", "-map", "[a]",
           "-t", f"{total:.2f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-1500:])
    return out


# ---------------------------------------------------------------- reel animado (Remotion, React)
REMOTION = Path(__file__).resolve().parent.parent / "remotion"


LAST_CAPA = {}  # foto usada na capa do último reel (para a capa da grade, que nunca fica só amarela)


def make_reel_dica(d: dict, foto: bytes, out: Path, musica: Path | None) -> Path:
    """Reel de serviço (DicaReel.tsx): foto com o gancho, uma informação por vez e "Segue o guizo"."""
    import io
    import shutil
    from PIL import Image
    from art import _font
    root, pub, brand = REMOTION, REMOTION / "public", REMOTION.parent / "assets" / "brand"
    pub.mkdir(parents=True, exist_ok=True)
    shutil.copy(_font(), pub / "Montserrat.ttf")
    shutil.copy(brand / "selo.png", pub / "selo.png")
    shutil.copy(brand / "simbolo_amarelo.png", pub / "simbolo.png")
    im = Image.open(io.BytesIO(foto)).convert("RGB")
    im.thumbnail((2000, 2000))
    im.save(pub / "dica.jpg", quality=90)
    if musica:
        shutil.copy(musica, pub / "dica.mp3")
    props = root / "props.json"
    props.write_text(json.dumps({k: d.get(k) for k in ("gancho", "destaque", "selo", "foco", "credito", "titulo", "itens", "rodape", "fim") if d.get(k)}
                                | {"img": "dica.jpg", "musica": "dica.mp3" if musica else None}, ensure_ascii=False), encoding="utf-8")
    if not (root / "node_modules" / "remotion").exists():
        subprocess.run(["npm", "install", "--no-audit", "--no-fund", "--loglevel=error"], cwd=root, check=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["node", "render.mjs", str(props), str(out.resolve())], cwd=root, capture_output=True, text=True)
    if r.returncode or not out.exists():
        raise RuntimeError("Remotion falhou: " + (r.stderr or r.stdout)[-1500:])
    return out


def cartaz_de_outra_data(data, dia) -> bool:
    """O cartaz diz 04/12 e o evento é "SEG 28"? Então é o cartaz da data antiga (MC Livinho, 27/12)."""
    m = re.match(r"\s*(\d{1,2})/\d{1,2}", str(data or ""))
    dias = [int(x) for x in re.findall(r"(?<![/\d])\d{1,2}(?!\d)", str(dia or ""))]
    return bool(m) and len(dias) == 1 and int(m.group(1)) != dias[0]


def cartaz_atrasado(lida, data_ev) -> bool:
    """O cartaz traz UMA data e ela é antes do dia do evento ("04/12" num show de 28/12): é o cartaz da data antiga."""
    from datetime import date
    datas = re.findall(r"\b(\d{1,2})/(\d{1,2})\b", str(lida or ""))
    try:
        ev = date.fromisoformat(str(data_ev)[:10])
        if len(datas) != 1:
            return False
        d, m = map(int, datas[0])
        c = date(ev.year, m, d)
        if (c - ev).days > 180:  # cartaz de dezembro para evento de janeiro
            c = date(ev.year - 1, m, d)
        return c < ev
    except ValueError:
        return False


def foto_do_gancho(gancho, evs):
    """Se a frase da capa fala de um evento ("MC Livinho toca segunda"), a foto da capa é a dele, não a do bar."""
    g = set(re.findall(r"\w{4,}", str(gancho).lower()))
    pts = [(len(g & set(re.findall(r"\w{4,}", str(e.get("nome", "")).lower()))), -k, e) for k, e in enumerate(evs) if e.get("cheia")]
    melhor = max(pts, key=lambda x: x[:2], default=None)
    return melhor[2] if melhor and melhor[0] else None


def make_reel_remotion(gancho: str, periodo: str, eventos: list, out: Path, seed: int, animada=False, min_fotos=3,
                       capa_busca: str = "") -> Path:
    """Reel de vários itens feito no Remotion: palavras entrando uma a uma, cartões com mola, foto com zoom,
    barra de progresso e transições. Precisa de Node (já vem no runner do GitHub)."""
    import shutil
    root = REMOTION
    pub = root / "public"
    pub.mkdir(parents=True, exist_ok=True)
    assets = root.parent / "assets"
    from art import _font  # baixa a Montserrat se ainda não tiver
    shutil.copy(_font(), pub / "Montserrat.ttf")
    shutil.copy(assets / "brand" / "mascote_festa.png", pub / "mascote_festa.png")
    shutil.copy(assets / "brand" / "selo.png", pub / "selo.png")
    evs = [{k: e.get(k) for k in ("nome", "dia", "hora", "onde", "preco", "categoria", "img", "info", "credito", "foco") if e.get(k)} for e in eventos]
    # foto baixada aqui (com Referer) e servida localmente: link remoto falha calado no render e o reel sai sem foto
    import io
    import requests
    from PIL import Image
    for f in pub.glob("foto_*.jpg"):
        f.unlink()
    for i, e in enumerate(evs):
        u = e.get("img")
        if not u or not str(u).startswith("http"):
            continue
        try:
            ref = "/".join(u.split("/")[:3]) + "/"
            r = requests.get(u, timeout=25, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                             "(KHTML, like Gecko) Chrome/131.0 Safari/537.36", "Referer": ref})
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content)).convert("RGB")
            if im.width < 400:
                raise ValueError(f"foto pequena {im.size}")
            # foto de verdade em pé/quadrada vai de tela cheia; cartaz (tem texto) e foto deitada vão inteiros sobre o desfoque
            cartaz = any(w in str(e.get("credito", "")).lower() for w in ("divulga", "arte", "cartaz", "flyer"))
            if not cartaz and im.width / im.height <= 1.05 and im.height >= 900:  # candidata a tela cheia: a IA confere se não é arte com texto
                try:
                    from writer import foto_tem_texto
                    b = io.BytesIO()
                    im.copy().resize((min(640, im.width), int(min(640, im.width) * im.height / im.width))).save(b, "JPEG", quality=80)
                    cartaz = bool(foto_tem_texto(b.getvalue()))
                except Exception as ex:
                    print("[reel] checagem de texto falhou:", ex)
            e["cheia"] = bool(not cartaz and im.width / im.height <= 1.05 and im.height >= 900)
            e["cartaz"] = bool(cartaz)
            if not e["cheia"]:  # cartaz: confere horário e preço com o que está escrito nele (o cartaz manda)
                try:
                    from writer import ler_cartaz
                    b = io.BytesIO()
                    c = im.copy()
                    c.thumbnail((1200, 1200))
                    c.save(b, "JPEG", quality=85)
                    lido = ler_cartaz(b.getvalue())
                    if len(lido.get("datas") or []) <= 1 and cartaz_de_outra_data(lido.get("data"), e.get("dia")):  # evento remarcado: o cartaz velho mostraria a data errada
                        print(f"[reel] cartaz com outra data ({lido.get('data')} x {e.get('dia')}), não uso: {e['nome']}")
                        e["cartaz"] = False
                        e.pop("img", None)
                        continue
                    h = str(lido.get("hora") or "").strip()
                    if h and re.fullmatch(r"\d{1,2}h(\d{2})?", h) and h != str(e.get("hora", "")).strip():
                        print(f"[reel] horário corrigido pelo cartaz: {e.get('hora')} -> {h} ({e['nome']})")
                        e["hora"] = h
                        eventos[i]["hora"] = h  # legenda e story usam o mesmo horário do vídeo
                    if lido.get("preco") and not e.get("preco"):
                        e["preco"] = lido["preco"]
                except Exception as ex:
                    print("[reel] conferência do cartaz falhou:", ex)
            im.thumbnail((1600, 1600))
            im.save(pub / f"foto_{i}.jpg", quality=90)
            e["img"] = f"foto_{i}.jpg"
            print(f"[reel] foto ok: {e['nome']}")
        except Exception as ex:
            print(f"[reel] SEM FOTO ({ex}): {e['nome']}")
            e.pop("img", None)
    # foto fraca (deitada, pequena) ou sem foto: imagem IA bem feita do assunto, tela cheia, com a nossa legenda
    # (ex.: Casinha do Papai Noel -> um Papai Noel genérico bem feito, em vez da foto ruim da casinha).
    # Cartaz do evento continua (ele tem as informações), só que integrado à tela.
    for i, e in enumerate(evs):
        if e.get("cheia") or e.get("cartaz"):
            continue
        try:
            from foto_ia import ilustrativa
            from writer import cena_evento
            from urllib.parse import unquote, urlparse
            u, _c = ilustrativa(cena_evento(e), "9:16")
            if u:
                im = Image.open(unquote(urlparse(u).path)).convert("RGB")
                im.thumbnail((1600, 1600))
                im.save(pub / f"foto_{i}.jpg", quality=90)
                e.update(img=f"foto_{i}.jpg", cheia=True, ia=True, foco="50% 35%", credito="Imagem ilustrativa (IA)")
                print(f"[reel] foto IA: {e['nome']}")
        except Exception as ex:
            print(f"[reel] foto IA falhou ({ex}): {e['nome']}")
    com_foto = [e for e in evs if e.get("img")]
    if len(com_foto) < min(min_fotos, len(evs)) or not com_foto:
        raise RuntimeError(f"Reel sem fotos suficientes ({len(com_foto)} de {len(evs)}): não publico reel sem foto.")
    evs = com_foto  # item sem foto fica só na legenda/story, não no vídeo
    n = len(evs)
    # cortes no ritmo da música: a duração de cada cena é em batidas (igual ao AgendaReel.tsx)
    bpm = [128, 132, 136][seed % 3] if animada else [118, 120, 124][seed % 3]
    b = 30 * 60 / bpm
    cap, ev, fim = round(4 * b) + 12, round(5 * b) + 12, round(4 * b) + 12
    dur = (cap + n * ev + fim - (n + 1) * 12) / 30
    make_track(pub / "musica.wav", dur + 0.5, seed, animada=animada, bpm=bpm)
    props = root / "props.json"
    # capa do reel: a foto mais limpa (sem texto por cima); reel de um lugar só não mostra "3 rolês"
    capa = foto_do_gancho(gancho, evs) or next((e for e in evs if e.get("cheia")), None)
    cred = capa.get("credito", "") if capa else ""
    if not capa and capa_busca:  # só cartaz com texto: capa com foto IA no padrão aprovado (assunto grande)
        try:
            from foto_ia import ilustrativa
            from urllib.parse import unquote, urlparse
            u, _c = ilustrativa(capa_busca, "9:16")
            if u:
                im = Image.open(unquote(urlparse(u).path)).convert("RGB")
                im.save(pub / "capa.jpg", quality=92)
                capa, cred = {"img": "capa.jpg", "cheia": True, "ia": True}, "Imagem ilustrativa (IA)"
                print("[reel] capa com foto IA:", capa_busca)
        except Exception as ex:
            print("[reel] capa IA falhou:", ex)
    if not capa and capa_busca:  # sem IA: foto ilustrativa de banco
        try:
            from news import stock_photos
            for u, c in stock_photos(capa_busca, 3):
                r = requests.get(u, timeout=25, headers={"User-Agent": "Mozilla/5.0"})
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                if im.width >= 900:
                    im.thumbnail((1600, 1600))
                    im.save(pub / "capa.jpg", quality=90)
                    capa, cred = {"img": "capa.jpg", "cheia": True}, "Imagem ilustrativa"
                    print("[reel] capa com foto ilustrativa:", capa_busca)
                    break
        except Exception as ex:
            print("[reel] foto da capa falhou:", ex)
    capa = capa or evs[0]
    LAST_CAPA.clear()
    LAST_CAPA.update({"path": str((pub / capa["img"]).resolve()), "credit": cred if capa.get("ia") else ("Imagem ilustrativa" if capa["img"] == "capa.jpg" else cred), "ia": bool(capa.get("ia")),
                      "cheia": bool(capa.get("cheia")), "foco": capa.get("foco")})
    um_lugar = len({str(e.get("onde", "")).strip().lower() for e in evs}) == 1 and len(evs) > 1
    props.write_text(json.dumps({"gancho": gancho, "periodo": periodo, "eventos": evs, "musica": "musica.wav", "bpm": bpm,
                                 "capa": {"img": capa.get("img"), "foco": capa.get("foco"), "cheia": bool(capa.get("cheia"))},
                                 "contagem": not um_lugar}, ensure_ascii=False), encoding="utf-8")
    if not (root / "node_modules" / "remotion").exists():
        subprocess.run(["npm", "install", "--no-audit", "--no-fund", "--loglevel=error"], cwd=root, check=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["node", "render.mjs", str(props), str(out.resolve())], cwd=root, capture_output=True, text=True)
    if r.returncode or not out.exists():
        raise RuntimeError("Remotion falhou: " + (r.stderr or r.stdout)[-1500:])
    return out
