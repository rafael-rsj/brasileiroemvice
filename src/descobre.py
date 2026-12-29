"""Descobre canais de informação sobre Cascavel-PR (não publica nada e não usa IA).
1) varre o Google Notícias com centenas de buscas e anota TODO veículo que já escreveu sobre a cidade;
2) testa cada site: tem feed próprio? tem busca em RSS? quando saiu a última notícia de Cascavel?
Resultado em state/fontes_descobertas.json, para a config/fontes.yaml ser montada só com o que respondeu.
Rodar: guizo.yml, comando "descobrir" (varredura) ou "testar_fontes" (só o passo 2, com config/fontes_candidatas.txt)."""
import concurrent.futures as cf
import html as _h
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlparse

import feedparser
import requests

ROOT = Path(__file__).resolve().parent.parent
PERFIS = ROOT / "state" / "perfis_descobertos.json"
SAIDA = ROOT / "state" / "fontes_descobertas.json"
CAND = ROOT / "config" / "fontes_candidatas.txt"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept-Language": "pt-BR,pt;q=0.9"}
BAIRROS = """Neva;Country;Pacaembu;Parque São Paulo;Lago Municipal;São Cristóvão;Cascavel Velho;Bairro Brasília;Interlagos;Floresta;Periolo;Morumbi;Cataratas;
Brasmadeira;Santa Cruz;Alto Alegre;Coqueiral;Parque Verde;Canadá;Cancelli;Claudete;Recanto Tropical;Universitário;Santa Felicidade;Maria Luiza;Santo Onofre;
Guarujá;14 de Novembro;Esmeralda;Santos Dumont;Pioneiros Catarinenses;Ciro Nardi;Riviera;Gralha Azul;Presidente;Sede Alvorada;Rio do Salto;São João do Oeste;
Juvinópolis;Espigão Azul;Navegantes;Colmeia;Avenida Brasil;Rua Paraná;Avenida Tancredo Neves;BR-277;BR-467;BR-369;Trevo Cataratas;Contorno Oeste""".replace("\n", "").split(";")
TEMAS = """prefeitura;câmara municipal;Sanepar;Copel;falta de água;falta de energia;temporal;granizo;chuva;frio;calor;Defesa Civil;bombeiros;PRF;Polícia Militar;Polícia Civil;
trânsito;Transitar;ônibus;aeroporto;voo;Unioeste;UTFPR;FAG;Univel;Unipar;vestibular;escola;creche;matrícula;vacina;dengue;UPA;hospital;Uopeccan;HUOP;Hospital São Lucas;
Agência do Trabalhador;vagas de emprego;concurso;Acic;Amic;Sebrae;Coopavel;Show Rural;agronegócio;cooperativa;indústria;investimento;inauguração;supermercado;Muffato;Havan;shopping;Catuaí;
JL Shopping;restaurante;show;festa;festival;teatro;cinema;feira;exposição;Natal;Ano Novo;carnaval;aniversário da cidade;Expovel;autódromo;Stock Car;Copa Truck;FC Cascavel;Cascavel Futsal;Stein;
futebol;corrida de rua;zoológico;parque;turismo;gastronomia;cerveja;igreja;Diocese;Catedral;procissão;moradia;Cohapar;imóveis;obra;asfalto;viaduto;ciclovia;Ferroeste;pedágio;
rodovia;combustível;gasolina;cesta básica;Procon;golpe;IPTU;IPVA;imposto;audiência pública;licitação;Ministério Público;Justiça;OAB;Exército;meio ambiente;reciclagem;coleta de lixo;
animais;adoção;doação de sangue;Hemocentro;voluntários;Provopar;APAE;idosos;autismo;mulheres;tecnologia;startup;inovação;robótica;ciência;prêmio;recorde;Tarobá;Catve;CGN;Biopark;
Itaipu;Governo do Paraná;Ratinho Junior;Renato Silva prefeito;Paranhos;cancelado;adiado;interditada;incêndio""".replace("\n", "").split(";")
CEARA = re.compile(r"cear[aá]|fortaleza|\bce\b|caponga|águas belas|barra nova|beberibe|pacajus|aquiraz|pindoretama|cobra|serpente|picad|animal peçonhento", re.I)


def _get(url, t=20):
    return requests.get(url, headers=UA, timeout=t, allow_redirects=True)


def _google(q):
    for espera in (1.2, 20, 60):
        time.sleep(espera)
        r = _get("https://news.google.com/rss/search?q=" + quote_plus(q) + "&hl=pt-BR&gl=BR&ceid=BR:pt-419")
        if r.status_code == 200:
            return feedparser.parse(r.content).entries
        if r.status_code not in (429, 503):
            return []
    return None


def varre(minutos=22):
    fim = time.time() + minutos * 60
    qs = [f'Cascavel "{b}" Paraná when:1y' for b in BAIRROS] + [f'Cascavel Paraná {t} when:1y' for t in TEMAS]
    hoje = datetime.now(timezone.utc)
    for s in range(40):  # semana a semana: pega veículo que aparece pouco
        a, b = hoje - timedelta(days=7 * (s + 1)), hoje - timedelta(days=7 * s)
        qs.append(f"Cascavel Paraná after:{a:%Y-%m-%d} before:{b:%Y-%m-%d}")
    if FUNDO:  # 2ª varredura: dia a dia (200 dias) e temas em períodos antigos, para achar veículo que aparece pouco
        qs = [f"Cascavel PR after:{hoje - timedelta(days=n + 1):%Y-%m-%d} before:{hoje - timedelta(days=n):%Y-%m-%d}" for n in range(200)]
        qs += [f"Cascavel oeste do Paraná {t} after:2025-01-01 before:2026-06-30" for t in TEMAS[::2]]
        qs += [f"{v} Cascavel Paraná when:1y" for v in VIZINHAS]
    v, feitas, falhas = {}, 0, 0
    for q in qs:
        if time.time() > fim or falhas >= 4:
            break
        es = _google(q)
        if es is None:
            falhas += 1
            continue
        feitas += 1
        for e in es:
            src = e.get("source") or {}
            dom = urlparse(src.get("href", "")).netloc.lower().removeprefix("www.")
            t = e.get("title", "")
            if not dom or "cascavel" not in t.lower():
                continue
            d = v.setdefault(dom, {"nome": src.get("title", ""), "titulos": {}, "ceara": 0, "ultima": ""})
            if t in d["titulos"]:
                continue
            d["titulos"][t] = 1
            d["ceara"] += bool(CEARA.search(t.rsplit(" - ", 1)[0]))
            if e.get("published_parsed"):
                d["ultima"] = max(d["ultima"], time.strftime("%Y-%m-%d", e.published_parsed))
    print(f"{feitas} de {len(qs)} buscas, {len(v)} veículos, {falhas} recusas do Google")
    return {k: {"nome": d["nome"], "n": len(d["titulos"]), "ceara": d["ceara"], "ultima": d["ultima"], "ex": list(d["titulos"])[:3]} for k, d in v.items()}


def _le(url):
    r = _get(url, 15)
    if r.status_code != 200 or not re.search(rb"<(rss|feed|rdf)", r.content[:3000], re.I):
        return None
    es = feedparser.parse(r.content).entries
    if not es:
        return None
    c = [e for e in es if "cascavel" in (e.get("title", "") + e.get("summary", "")).lower()]
    dt = lambda l: max([time.strftime("%Y-%m-%d", e.published_parsed) for e in l if e.get("published_parsed")] or [""])
    return {"url": url, "itens": len(es), "cascavel": len(c), "ultima": dt(es), "ultima_cascavel": dt(c)}


PR = re.compile(r"cascavel\s*[-–/,(|]*\s*(pr\b|paran[aá])", re.I)
DDD = re.compile(r"\(?\b45\)?[\s.-]{0,2}9?\s?\d{4}[\s.-]?\d{4}")
NOTICIAS = re.compile(r"/(noticias?|news|blog|imprensa|comunicacao|ultimas|informativo|avisos?|comunicados?|agenda|eventos?|programacao)(/|$|\?|\.)", re.I)
IG = re.compile(r"instagram\.com/([A-Za-z0-9_.]{3,30})")
LIXO_IG = {"p", "reel", "reels", "explore", "accounts", "stories", "tv", "about", "developer", "legal", "instagram", "share", "embed.js", "popular", "web"}


def testa(dom):
    """O melhor caminho para ler este site: feed de Cascavel > feed geral > página de notícias vigiada. Guarda a prova de que é daqui."""
    from canais import titulos
    base = dom if dom.startswith("http") else f"https://{dom}"
    out = {"site": 0, "busca": None, "feed": None, "pagina": None, "v": 2}
    html, final = "", base
    try:
        r = _get(base, 15)
        out["site"], html, final = r.status_code, r.text[:900000], r.url
        out["cita"], out["pr"], out["ddd"] = html.lower().count("cascavel"), len(PR.findall(html)), len(set(DDD.findall(html)))
        out["ig"] = sorted({h.strip(".").lower() for h in IG.findall(html)} - LIXO_IG)[:4]
        out["titulo"] = _h.unescape((re.findall(r"<title[^>]*>(.*?)</title>", html, re.S | re.I) or [""])[0]).strip()[:90]
    except Exception as e:
        out["erro"] = str(e)[:80]
    raiz = f"{urlparse(final).scheme}://{urlparse(final).netloc}"
    alt = [urljoin(final, m) for m in re.findall(r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*href=["\']([^"\']+)', html)][:3]
    if out["site"] == 0 and "erro" in out:
        return out
    for u in (f"{raiz}/?s=cascavel&feed=rss2", f"{raiz}/tag/cascavel/feed/", f"{raiz}/category/cascavel/feed/"):
        try:
            f = _le(u)
            if f and f["cascavel"] >= 2:
                out["busca"] = f
                break
        except Exception:
            pass
    for u in [*alt, f"{raiz}/feed/", f"{raiz}/rss", f"{raiz}/rss.xml", f"{raiz}/feed.xml"]:
        if "comments" in u:
            continue
        try:
            f = _le(u)
            if f:
                out["feed"] = f
                break
        except Exception:
            pass
    if html and not out["feed"]:
        melhor = (len(titulos(html, final)), final, sum("cascavel" in t.lower() for t, _ in titulos(html, final)))
        links = list(dict.fromkeys(urljoin(final, l) for l in re.findall(r'href=["\']([^"\'#]+)', html) if NOTICIAS.search(l)))
        for u in [l for l in links if urlparse(l).netloc.endswith(urlparse(raiz).netloc.removeprefix("www."))][:4]:
            try:
                r = _get(u, 12)
                t = titulos(r.text, r.url) if r.status_code == 200 else []
                if len(t) > melhor[0] * 1.2:
                    melhor = (len(t), r.url, sum("cascavel" in x.lower() for x, _ in t))
            except Exception:
                pass
        if melhor[0] >= 3:
            out["pagina"] = {"url": melhor[1], "titulos": melhor[0], "cascavel": melhor[2]}
    return out


CATEGORIAS = """notícias;jornal;rádio;tv;revista;blog;portal;prefeitura;câmara municipal;secretaria de saúde;secretaria de educação;secretaria de cultura;secretaria de esporte;trânsito transporte coletivo;
aeroporto;rodoviária;defesa civil;bombeiros;polícia;guarda municipal;agência do trabalhador;concurso público;diário oficial;conselho municipal;universidade;faculdade;colégio;escola particular;curso técnico;
hospital;clínica;laboratório;unimed;plano de saúde;hemocentro;APAE;ONG;proteção animal;asilo;associação de moradores;rotary;lions;maçonaria;igreja;paróquia;diocese;igreja evangélica;
associação comercial;sindicato;sindicato rural;sindicato dos trabalhadores;conselho regional;OAB;CREA;cooperativa;agro;feira agropecuária;centro de eventos;casa de shows;balada;bar com música ao vivo;pub;
restaurante;churrascaria;pizzaria;hamburgueria;cervejaria;sorveteria;cafeteria;confeitaria;food park;shopping;supermercado;atacado;loja de móveis;concessionária;construtora;imobiliária;hotel;motel;
cinema;teatro;museu;biblioteca;centro cultural;escola de música;escola de dança;companhia de teatro;orquestra;festival;feira de artesanato;feira do produtor;parque aquático;parque de diversões;zoológico;
clube social;clube de campo;futebol;futsal;handebol;vôlei;basquete;atletismo;corrida de rua;ciclismo;autódromo;kart;motoclube;tênis;natação;academia;crossfit;artes marciais;paradesporto;
rodeio;CTG;leilão;carros antigos;games;coworking;startup;parque tecnológico;incubadora;empresa de ônibus;energia;saneamento;coleta de lixo;concessionária de rodovia;transportadora;
cemitério;funerária;cartório;fórum;ministério público;justiça federal;receita federal;exército;aeroclube;observatório social;turismo;passeios;chácara para eventos;casamento;formatura;fotografia;
ingressos;eventos;agenda cultural;shows 2027;réveillon;carnaval;páscoa;expovel;festa junina;natal;stand up;palestra;congresso;workshop;vestibular;bolsa de estudo;estágio;vagas de emprego""".replace("\n", "").split(";")
VIZINHAS = """Toledo;Corbélia;Cafelândia;Santa Tereza do Oeste;Lindoeste;Catanduvas;Céu Azul;Vera Cruz do Oeste;Braganey;Nova Aurora;Tupãssi;Ubiratã;Guaraniaçu;Campo Bonito;Ibema;Boa Vista da Aparecida;
Capitão Leônidas Marques;Três Barras do Paraná;Quedas do Iguaçu;Matelândia;Medianeira;Marechal Cândido Rondon;Palotina;Assis Chateaubriand;Goioerê;Laranjeiras do Sul;Realeza;oeste do Paraná""".replace("\n", "").split(";")
FUNDO = True
GRANDES = re.compile(r"(^|\.)(facebook|youtube|tiktok|linkedin|twitter|x|wikipedia|google|tripadvisor|booking|mercadolivre|olx|amazon|bing|microsoft|pinterest|waze|ifood|glassdoor|indeed|jusbrasil|econodata|cnpj\.biz|"
                     r"telelistas|guiamais|apontador|solutudo|yelp|foursquare|kekanto|reclameaqui|vivareal|zapimoveis|imovelweb|chavesnamao|decolar|trivago|airbnb|tunein|streema|spotify|whatsapp)\.", re.I)


def varre_web(minutos=14):
    """Busca comum do Bing (não a de notícias): acha instituições, casas e perfis do Instagram da cidade, sem tocar no Instagram."""
    fim = time.time() + minutos * 60
    qs = [f"{c} Cascavel Paraná" for c in CATEGORIAS] + [f"notícias de {v} Paraná portal" for v in VIZINHAS] + [f'site:instagram.com "Cascavel" PR {c}' for c in CATEGORIAS]
    sites, perfis, feitas = {}, {}, 0

    def busca(q):
        out = []
        for ini in (1, 11, 21):
            if time.time() > fim:
                break
            try:
                r = _get(f"https://www.bing.com/search?q={quote_plus(q)}&format=rss&setlang=pt-BR&cc=BR&first={ini}", 15)
                es = feedparser.parse(r.content).entries if r.status_code == 200 else []
            except Exception:
                es = []
            out += [(e.get("link", ""), e.get("title", ""), e.get("summary", "")) for e in es]
            if len(es) < 5:
                break
            time.sleep(0.6)
        return q, out

    with cf.ThreadPoolExecutor(4) as ex:
        for q, rs in ex.map(busca, qs):
            feitas += bool(rs)
            for link, t, resumo in rs:
                u = urlparse(link)
                dom = u.netloc.lower().removeprefix("www.")
                if dom.endswith("instagram.com"):
                    h = u.path.strip("/").split("/")[0].lower()
                    m = re.search(r"@([A-Za-z0-9_.]{3,30})", t)
                    h = m.group(1).lower() if m else h
                    if h and h not in LIXO_IG and "cascavel" in f"{t} {resumo} {h}".lower() and not CEARA.search(f"{t} {resumo}"):
                        perfis.setdefault(h, {"t": t[:80], "r": resumo[:160]})
                elif dom and not GRANDES.search("." + dom) and "cascavel" in f"{t} {resumo} {dom}".lower() or dom and q.startswith("notícias de"):
                    sites.setdefault(dom, {"nome": t[:80], "n": 0, "web": True, "q": q[:50]})
    print(f"busca web: {feitas} de {len(qs)} responderam, {len(sites)} sites, {len(perfis)} perfis do Instagram")
    return sites, perfis


def roda(varredura=True):
    antes = json.loads(SAIDA.read_text(encoding="utf-8")) if SAIDA.exists() else {}
    antes = {k: d for k, d in antes.items() if not d.get("web")}  # sobra da busca ruim
    if varredura:
        for k, d in varre().items():
            v = antes.setdefault(k, {})
            v.update({**d, "n": max(d["n"], v.get("n", 0)), "ultima": max(d["ultima"], v.get("ultima", ""))})
        # varre_web() saiu daqui: do servidor o buscador só devolve lixo (29/12)
    if CAND.exists():
        for l in CAND.read_text(encoding="utf-8").splitlines():
            l = l.split("#")[0].strip()
            if l:
                antes.setdefault(l, {"nome": l, "n": 0, "candidata": True})
    alvo = [k for k, d in antes.items() if (d.get("teste") or {}).get("v") != 2 and (d.get("candidata") or d.get("web") or d.get("n", 0) - d.get("ceara", 0) >= 1)]
    print(len(alvo), "sites para testar")
    with cf.ThreadPoolExecutor(40) as ex:
        for k, r in zip(alvo, ex.map(testa, alvo)):
            antes[k]["teste"] = r
    SAIDA.write_text(json.dumps(antes, ensure_ascii=False, indent=0), encoding="utf-8")
    ok = [d for d in antes.values() if d.get("teste", {}).get("busca") or d.get("teste", {}).get("feed")]
    print(f"{len(antes)} canais no total; {len(ok)} com feed próprio funcionando")
