"""Gasolina e etanol mais baratos de Cascavel, posto por posto, pela pesquisa semanal da ANP (dado oficial, público).
Página da ANP: 'Levantamento de Preços de Combustíveis (últimas semanas pesquisadas)' -> planilha revendas_lpc_*.xlsx."""
import io
import os
import re
import unicodedata

import requests

PAGINA = "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/arquivos-precos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas"
BASE = "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/arquivos-precos/arquivos-lpc/{ano}/revendas_lpc_{a}{s1}{b}.xlsx"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", "Accept-Language": "pt-BR,pt;q=0.9"}


UFS = {"PR": "PARANA", "SC": "SANTA CATARINA", "SP": "SAO PAULO"}


def _n(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().upper().strip()


def _semana(u):
    d = re.findall(r"(\d{4})[_-](\d{2})[_-](\d{2})", u)
    return f"{d[0][2]}/{d[0][1]} a {d[1][2]}/{d[1][1]}" if len(d) >= 2 else ""


def planilha(atras=0):
    """(url, semana 'dd/mm a dd/mm') da planilha por posto: a mais nova, ou a de `atras` semanas antes.
    Lê a página da ANP; se o site barrar, tenta o endereço das últimas semanas (domingo a sábado) direto."""
    try:
        r = requests.get(PAGINA, headers=UA, timeout=40)
        links = re.findall(r'href="([^"]*revendas_lpc[^"]*\.xlsx)"', r.text)
        print(f"[ANP] página {r.status_code}, {len(r.text)} bytes, {len(links)} planilhas")
        if links:
            links = list(dict.fromkeys(links))  # a página repete link
            links.sort(key=lambda x: "".join(re.findall(r"\d{4}[_-]\d{2}[_-]\d{2}", x)[-1:]).replace("-", "").replace("_", ""), reverse=True)
            u = links[min(atras, len(links) - 1)]
            u = u if u.startswith("http") else "https://www.gov.br" + u
            return u, _semana(u)
    except Exception as e:
        print("[ANP] página falhou:", str(e)[:150])
    from datetime import date, timedelta
    hoje = date.today()
    sab = hoje - timedelta(days=(hoje.weekday() + 2) % 7 or 7)  # último sábado
    for k in range(atras, 4):
        fim = sab - timedelta(weeks=k)
        ini = fim - timedelta(days=6)
        for a, s1, b in ((ini.strftime("%Y_%m_%d"), "-", fim.strftime("%Y_%m_%d")), (ini.strftime("%Y_%m_%d"), "_", fim.strftime("%Y-%m-%d")),
                         (ini.strftime("%Y-%m-%d"), "_", fim.strftime("%Y-%m-%d"))):
            u = BASE.format(ano=fim.year, a=a, s1=s1, b=b)
            try:
                h = requests.head(u, headers=UA, timeout=20, allow_redirects=True)
                if h.ok and "html" not in h.headers.get("content-type", ""):
                    return u, _semana(u)
            except Exception:
                pass
    raise RuntimeError("planilha da ANP não encontrada")


ACENTO = {"Sao": "São", "Joao": "João", "Jose": "José", "Goncalves": "Gonçalves", "Parana": "Paraná", "Brasilia": "Brasília", "Antonio": "Antônio", "Comercio": "Comércio", "Petroleo": "Petróleo",
          "Vitoria": "Vitória", "America": "América", "Claudia": "Cláudia", "Regiao": "Região", "Industrial": "Industrial", "Coqueiral": "Coqueiral", "Sta": "Santa", "Sto": "Santo"}


def _bonito(t: str) -> str:
    """Nome da planilha da ANP (tudo maiúsculo e sem acento) em português de gente: "PARQUE SAO PAULO" vira "Parque São Paulo"."""
    t = re.sub(r"\s+", " ", str(t or "")).strip().title()
    t = re.sub(r"\b(De|Da|Do|Dos|Das|E)\b", lambda m: m.group(0).lower(), t)
    t = re.sub(r"\b\w+\b", lambda m: ACENTO.get(m.group(0), m.group(0)), t)
    return t[:1].upper() + t[1:]


def _nome_posto(t: str) -> str:
    """Tira a razão social do nome: "STOPETROLEO S.A. - COMERCIO DE DERIVADOS" vira "Stopetroleo"."""
    t = re.split(r"\s+-\s+|(?i:\s+S[./]?\s?A\.?(?=\s|$))|(?i:\s+comercio de\b)", str(t or ""))[0]
    t = re.sub(r"(?i)\b(ltda|eireli|me|epp|s/?a|com\.? de comb\w*)\b\.?", "", t).strip(" -.,")
    return _bonito(t)[:34]


def precos(cidade="CASCAVEL", uf="PR", atras=0):
    """{'GASOLINA COMUM': [ {posto, endereco, bairro, bandeira, preco}, ... ordenado ], 'ETANOL HIDRATADO': [...], ...}"""
    from openpyxl import load_workbook
    u, semana = planilha(atras)
    r = requests.get(u, headers=UA, timeout=90)
    print(f"[ANP] planilha {r.status_code}, {len(r.content)} bytes, semana {semana}")
    wb = load_workbook(io.BytesIO(r.content), read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    cols, out = None, {}
    for row in ws.iter_rows(values_only=True):
        if cols is None:
            cab = [_n(c) for c in row]
            if any("MUNICIPIO" in c for c in cab) and any("PRODUTO" in c for c in cab):
                ach = lambda *ks: next((i for i, c in enumerate(cab) if all(k in c for k in ks)), None)
                cols = {"mun": ach("MUNICIPIO"), "uf": ach("ESTADO") if ach("ESTADO") is not None else ach("UF"),
                        "prod": ach("PRODUTO"), "preco": ach("PRECO") if ach("PRECO") is not None else ach("VALOR"),
                        "fantasia": ach("FANTASIA"), "razao": ach("RAZAO"), "end": ach("ENDERECO"), "num": ach("NUMERO"),
                        "bairro": ach("BAIRRO"), "bandeira": ach("BANDEIRA")}
            continue
        g = lambda k: row[cols[k]] if cols.get(k) is not None and cols[k] < len(row) else None
        if _n(g("mun")) != cidade or (cols["uf"] is not None and _n(g("uf")) not in (uf, UFS.get(uf, uf))):
            continue
        try:
            p = float(str(g("preco")).replace(",", "."))
        except ValueError:
            continue
        nome = str(g("fantasia") or "").strip()
        if not nome or _n(nome) in ("", "NONE", "-"):
            nome = str(g("razao") or "").strip()
        end = " ".join(str(x).strip().title() for x in (g("end"), g("num")) if x and str(x).strip() not in ("None", "S/N", "SN"))
        nome = _nome_posto(nome) or "Posto"
        out.setdefault(_n(g("prod")), []).append({"posto": nome, "endereco": _bonito(end)[:50], "bairro": _bonito(g("bairro"))[:30],
                                                 "bandeira": str(g("bandeira") or "").title(), "preco": p})
    for k in out:
        out[k].sort(key=lambda x: x["preco"])
    if not out and cols is None:  # formato mudou: mostra no log o cabeçalho e uma linha de Cascavel pra ajustar
        print("[ANP] colunas:", cols)
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i < 12 or any(_n(c) == cidade for c in row):
                print("[ANP] linha", i, [str(c)[:25] for c in row][:18])
            if i > 12 and any(_n(c) == cidade for c in row):
                break
    print("[ANP] produtos em", cidade, {k: len(v) for k, v in out.items()})
    return out, semana


def resumo(cidade="CASCAVEL"):
    dados, semana = precos(cidade)
    # a ANP não visita toda cidade toda semana (nas duas antes do Natal de 2026 Cascavel ficou de fora): vale a anterior.
    # Na prévia (DRY_RUN) olha mais para trás, só para dar para ver a arte com dado de verdade.
    for k in range(1, 6 if os.environ.get("DRY_RUN") == "1" else 2):
        if dados:
            break
        dados, semana = precos(cidade, atras=k)
    gas = next((v for k, v in dados.items() if "GASOLINA" in k and "ADITIV" not in k), [])
    eta = next((v for k, v in dados.items() if "ETANOL" in k), [])
    if len(gas) < 3:
        raise RuntimeError(f"poucos postos de {cidade} na planilha ({len(gas)})")
    media = lambda l: sum(x["preco"] for x in l) / len(l) if l else 0
    return {"semana": semana, "gasolina": gas, "etanol": eta, "media_gas": media(gas), "media_eta": media(eta),
            "postos": len(gas), "compensa_etanol": bool(eta) and media(eta) / media(gas) <= 0.7}
