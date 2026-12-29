"""Descobre canais de informação sobre Cascavel-PR (não publica nada e não usa IA).
1) varre o Google Notícias com centenas de buscas e anota TODO veículo que já escreveu sobre a cidade;
2) testa cada site: tem feed próprio? tem busca em RSS? quando saiu a última notícia de Cascavel?
Resultado em state/fontes_descobertas.json, para a config/fontes.yaml ser montada só com o que respondeu.
Rodar: guizo.yml, comando "descobrir" (varredura) ou "testar_fontes" (só o passo 2, com config/fontes_candidatas.txt)."""
import concurrent.futures as cf
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlparse

import feedparser
import requests

ROOT = Path(__file__).resolve().parent.parent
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


def testa(dom):
    """O melhor caminho para ler este site: busca de Cascavel em RSS (só traz o que interessa) > feed geral > só a página."""
    base = dom if dom.startswith("http") else f"https://{dom}"
    base, _, extra = base.partition("|")
    out = {"site": 0, "busca": None, "feed": None}
    try:
        r = _get(base, 15)
        out["site"] = r.status_code
        raiz = f"{urlparse(r.url).scheme}://{urlparse(r.url).netloc}"
        alt = [urljoin(r.url, m) for m in re.findall(r'<link[^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]*href=["\']([^"\']+)', r.text)][:3]
        out["cita"] = r.text.lower().count("cascavel")
    except Exception as e:
        out["erro"] = str(e)[:80]
        raiz, alt = base.rstrip("/"), []
    for u in (f"{raiz}/?s=cascavel&feed=rss2", f"{raiz}/tag/cascavel/feed/"):
        try:
            f = _le(u)
            if f and f["cascavel"] >= 2:
                out["busca"] = f
                break
        except Exception:
            pass
    for u in [*alt, f"{raiz}/feed/", f"{raiz}/rss", f"{raiz}/rss.xml", f"{raiz}/feed.xml", f"{raiz}/feeds/posts/default?alt=rss"]:
        if "comments" in u:
            continue
        try:
            f = _le(u)
            if f:
                out["feed"] = f
                break
        except Exception:
            pass
    return out


def roda(varredura=True):
    antes = json.loads(SAIDA.read_text(encoding="utf-8")) if SAIDA.exists() else {}
    if varredura:
        for k, d in varre().items():
            antes.setdefault(k, {}).update(d)
    if CAND.exists():
        for l in CAND.read_text(encoding="utf-8").splitlines():
            l = l.split("#")[0].strip()
            if l:
                antes.setdefault(l, {"nome": l, "n": 0, "candidata": True})
    alvo = [k for k, d in antes.items() if "teste" not in d and (d.get("candidata") or d.get("n", 0) - d.get("ceara", 0) >= 1)]
    print(len(alvo), "sites para testar")
    with cf.ThreadPoolExecutor(24) as ex:
        for k, r in zip(alvo, ex.map(testa, alvo)):
            antes[k]["teste"] = r
    SAIDA.write_text(json.dumps(antes, ensure_ascii=False, indent=0), encoding="utf-8")
    ok = [d for d in antes.values() if d.get("teste", {}).get("busca") or d.get("teste", {}).get("feed")]
    print(f"{len(antes)} canais no total; {len(ok)} com feed próprio funcionando")
