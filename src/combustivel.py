"""Gasolina e etanol mais baratos de Cascavel, posto por posto, pela pesquisa semanal da ANP (dado oficial, público).
Página da ANP: 'Levantamento de Preços de Combustíveis (últimas semanas pesquisadas)' -> planilha revendas_lpc_*.xlsx."""
import io
import re
import unicodedata

import requests

PAGINA = "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}


def _n(t):
    return unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().upper().strip()


def planilha():
    """(url, semana 'dd/mm a dd/mm') da planilha mais nova por posto."""
    html = requests.get(PAGINA, headers=UA, timeout=40).text
    links = re.findall(r'href="([^"]*revendas_lpc[^"]*\.xlsx)"', html)
    if not links:
        raise RuntimeError("planilha da ANP não encontrada")
    u = links[0] if links[0].startswith("http") else "https://www.gov.br" + links[0]
    d = re.findall(r"(\d{4})[_-](\d{2})[_-](\d{2})", u)
    semana = f"{d[0][2]}/{d[0][1]} a {d[1][2]}/{d[1][1]}" if len(d) >= 2 else ""
    return u, semana


def precos(cidade="CASCAVEL", uf="PR"):
    """{'GASOLINA COMUM': [ {posto, endereco, bairro, bandeira, preco}, ... ordenado ], 'ETANOL HIDRATADO': [...], ...}"""
    from openpyxl import load_workbook
    u, semana = planilha()
    wb = load_workbook(io.BytesIO(requests.get(u, headers=UA, timeout=90).content), read_only=True, data_only=True)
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
        if _n(g("mun")) != cidade or (cols["uf"] is not None and _n(g("uf")) != uf):
            continue
        try:
            p = float(str(g("preco")).replace(",", "."))
        except ValueError:
            continue
        nome = str(g("fantasia") or "").strip()
        if not nome or _n(nome) in ("", "NONE", "-"):
            nome = str(g("razao") or "").strip()
        end = " ".join(str(x).strip().title() for x in (g("end"), g("num")) if x and str(x).strip() not in ("None", "S/N", "SN"))
        nome = re.sub(r"(?i)\b(ltda|eireli|me|epp|s/?a|comercio de combustiveis|com\.? de comb\w*)\b\.?", "", nome).strip(" -.,")
        out.setdefault(_n(g("prod")), []).append({"posto": nome.title()[:40], "endereco": end[:50], "bairro": str(g("bairro") or "").title()[:30],
                                                 "bandeira": str(g("bandeira") or "").title(), "preco": p})
    for k in out:
        out[k].sort(key=lambda x: x["preco"])
    return out, semana


def resumo(cidade="CASCAVEL"):
    dados, semana = precos(cidade)
    gas = next((v for k, v in dados.items() if "GASOLINA" in k and "ADITIV" not in k), [])
    eta = next((v for k, v in dados.items() if "ETANOL" in k), [])
    if len(gas) < 3:
        raise RuntimeError(f"poucos postos de {cidade} na planilha ({len(gas)})")
    media = lambda l: sum(x["preco"] for x in l) / len(l) if l else 0
    return {"semana": semana, "gasolina": gas, "etanol": eta, "media_gas": media(gas), "media_eta": media(eta),
            "postos": len(gas), "compensa_etanol": bool(eta) and media(eta) / media(gas) <= 0.7}
