"""Previsão do dia em Cascavel (Open-Meteo, grátis e sem chave) para o story das 7h."""
from datetime import datetime, timedelta, timezone

import requests

from news import load_cfg

WMO = {0: "céu limpo", 1: "quase sem nuvens", 2: "parcialmente nublado", 3: "nublado", 45: "neblina", 48: "neblina",
       51: "garoa fraca", 53: "garoa", 55: "garoa forte", 61: "chuva fraca", 63: "chuva", 65: "chuva forte",
       71: "neve fraca", 80: "pancadas de chuva", 81: "pancadas de chuva", 82: "temporal", 95: "trovoadas",
       96: "trovoadas com granizo", 99: "trovoadas com granizo"}
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def today() -> dict:
    c = load_cfg()["clima"]
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=20, params={
        "latitude": c["lat"], "longitude": c["lon"], "timezone": "America/Sao_Paulo", "forecast_days": 1,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max,weather_code"})
    r.raise_for_status()
    d = r.json()["daily"]
    mx, mn = round(d["temperature_2m_max"][0]), round(d["temperature_2m_min"][0])
    chuva, vento = int(d["precipitation_probability_max"][0] or 0), round(d["wind_speed_10m_max"][0])
    desc = WMO.get(int(d["weather_code"][0]), "tempo firme")
    if chuva >= 60:
        dica = "Dia de guarda-chuva na bolsa. Avenida alagada não perdoa 🌧"
    elif mn <= 10:
        dica = "Madrugada gelada: casaco, meia grossa e chimarrão 🧉"
    elif vento >= 30:
        dica = "O famoso vento de Cascavel tá com tudo hoje. Segura o boné 💨"
    elif mx >= 31:
        dica = "Calorão! Água na garrafinha e fim de tarde no Lago 💧"
    else:
        dica = "Tempo bom pra rolê. Bora aproveitar o dia 😎"
    # Clima só vira story quando foge do normal (o celular de todo mundo já tem app do tempo)
    motivo = ""
    if mx >= 33:
        motivo, dica = "calor", "Calorão fora do normal. Água na garrafinha e sombra 💧"
    elif mn <= 5:
        motivo, dica = "frio", "Frio de verdade: casaco, meia grossa e chimarrão 🧉"
    elif chuva >= 85 and int(d["weather_code"][0]) in (65, 81, 82, 95, 96, 99):
        motivo, dica = "temporal", "Previsão de chuva forte. Cuidado com as avenidas alagadas 🌧"
    elif vento >= 50:
        motivo, dica = "vento", "Ventania forte prevista. Atenção com galho e destelhamento 💨"
    now = datetime.now(timezone(timedelta(hours=-3)))
    return {"max": mx, "min": mn, "chuva": chuva, "vento": vento, "descricao": desc, "dica": dica, "extremo": motivo,
            "dia": f"{DIAS[now.weekday()]}, {now.day} de {MESES[now.month - 1]}"}


def noite(data: str) -> dict:
    """Previsão das 20h às 2h de uma data (AAAA-MM-DD), para "vai chover na virada?". {} se não der."""
    from datetime import date
    try:
        c = load_cfg()["clima"]
        amanha = (date.fromisoformat(data) + timedelta(days=1)).isoformat()
        r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=25, params={
            "latitude": c["lat"], "longitude": c["lon"], "timezone": "America/Sao_Paulo", "start_date": data, "end_date": amanha,
            "hourly": "precipitation,precipitation_probability,temperature_2m"})
        r.raise_for_status()
        h = r.json()["hourly"]
        ks = [i for i, t in enumerate(h["time"]) if (t[:10] == data and int(t[11:13]) >= 20) or (t[:10] == amanha and int(t[11:13]) <= 2)]
        return {"prob": max(int(h["precipitation_probability"][i] or 0) for i in ks), "mm": sum(float(h["precipitation"][i] or 0) for i in ks),
                "temp": round(sum(h["temperature_2m"][i] for i in ks) / len(ks))}
    except Exception as e:
        print("Previsão da noite falhou:", str(e)[:120])
        return {}


DIAS_CURTO = ["SEG", "TER", "QUA", "QUI", "SEX", "SÁB", "DOM"]


def semana(passados=2, futuros=5) -> dict:
    """Chuva dos últimos dias e previsão dos próximos (hoje incluído), para o post autoral "a semana de chuva".
    Os milímetros são do modelo de previsão (estimativa), não de estação: o post tem que dizer isso."""
    from datetime import date
    c = load_cfg()["clima"]
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=25, params={
        "latitude": c["lat"], "longitude": c["lon"], "timezone": "America/Sao_Paulo", "past_days": passados, "forecast_days": futuros,
        "daily": "precipitation_sum,precipitation_probability_max,temperature_2m_max,temperature_2m_min,weather_code"})
    r.raise_for_status()
    d = r.json()["daily"]
    dias = []
    for i, t in enumerate(d["time"]):
        dt = date.fromisoformat(t)
        dias.append({"data": t, "dia": DIAS_CURTO[dt.weekday()], "ddmm": f"{dt.day:02d}/{dt.month:02d}",
                     "mm": float(d["precipitation_sum"][i] or 0), "prob": int(d["precipitation_probability_max"][i] or 0),
                     "max": round(d["temperature_2m_max"][i]), "min": round(d["temperature_2m_min"][i]),
                     "desc": WMO.get(int(d["weather_code"][i] or 0), "tempo firme"), "codigo": int(d["weather_code"][i] or 0)})
    return {"passados": dias[:passados], "proximos": dias[passados:]}
