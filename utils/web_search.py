"""
WebSearch — Real vaqtda internet qidiruvi (CBU.uz kurslar, Ob-havo, DuckDuckGo)
temp_master_zip loyihasi uchun. API kalit talab etmaydi.
"""
import re
import requests
from urllib.parse import quote


def _fetch_cbu_rates(query_lower: str) -> str:
    """O'zbekiston Markaziy Banki (cbu.uz) dan real vaqt valyuta kurslarini olish."""
    rate_kw = ("kurs", "dollar", "usd", "evro", "eur", "rubl", "rub", "valyuta", "so'm", "som")
    if not any(k in query_lower for k in rate_kw):
        return ""
    try:
        r = requests.get("https://cbu.uz/uz/arkhiv-kursov-valyut/json/", timeout=6)
        if r.status_code != 200:
            return ""
        data = r.json()
        wanted = {"USD", "EUR", "RUB", "GBP"}
        lines = []
        date_str = ""
        for item in data:
            ccy = item.get("Ccy")
            if ccy in wanted:
                date_str = item.get("Date", date_str)
                lines.append(
                    f"- 1 {ccy} ({item.get('CcyNm_UZ', ccy)}): {item.get('Rate')} so'm (o'zgarish: {item.get('Diff')})"
                )
        if lines:
            return f"[MARKAZIY BANK KURSLARI (cbu.uz | {date_str})]\n" + "\n".join(lines)
    except Exception:
        pass
    return ""


def _fetch_weather(query_lower: str) -> str:
    """Ob-havo so'ralganda wttr.in orqali real vaqt ma'lumotini olish."""
    weather_kw = ("havo", "ob-havo", "ob havo", "pogoda", "weather", "harorat", "yomg'ir", "qor")
    if not any(k in query_lower for k in weather_kw):
        return ""
    city = "Tashkent"
    city_map = {
        "sirdaryo": "Gulistan", "guliston": "Gulistan", "toshkent": "Tashkent",
        "samarqand": "Samarkand", "buxoro": "Bukhara", "andijon": "Andijan",
        "farg'ona": "Fergana", "namangan": "Namangan", "xorazm": "Urgench",
        "navoiy": "Navoiy", "qarshi": "Karshi", "termiz": "Termez", "nukus": "Nukus",
    }
    for uz_name, en_name in city_map.items():
        if uz_name in query_lower:
            city = en_name
            break
    try:
        r = requests.get(f"https://wttr.in/{quote(city)}?format=j1", timeout=6)
        if r.status_code == 200:
            cur = r.json().get("current_condition", [{}])[0]
            temp = cur.get("temp_C", "?")
            feels = cur.get("FeelsLikeC", "?")
            hum = cur.get("humidity", "?")
            wind = cur.get("windspeedKmph", "?")
            desc = (cur.get("weatherDesc") or [{}])[0].get("value", "")
            return (
                f"[REAL VAQT OB-HAVO ({city})]\n"
                f"- Harorat: {temp}°C (his qilinishi: {feels}°C)\n"
                f"- Holat: {desc} | Namlik: {hum}% | Shamol: {wind} km/soat"
            )
    except Exception:
        pass
    return ""


def web_search(query: str, max_results: int = 3) -> str:
    """
    CBU.uz + Ob-havo + DuckDuckGo Instant Answer / HTML fallback.
    Sinxron versiya (asyncio ichida run_in_executor bilan ishlatiladi).
    """
    q_clean = (query or "").strip()
    if not q_clean:
        return ""
    q_lower = q_clean.lower()

    sections = []
    cbu_block = _fetch_cbu_rates(q_lower)
    if cbu_block:
        sections.append(cbu_block)

    weather_block = _fetch_weather(q_lower)
    if weather_block:
        sections.append(weather_block)

    # 1. DuckDuckGo Instant Answer API
    ddg_results = []
    try:
        url = f"https://api.duckduckgo.com/?q={quote(q_clean)}&format=json&no_html=1&skip_disambig=1"
        resp = requests.get(url, timeout=8)
        resp.encoding = "utf-8"
        data = resp.json()

        if data.get("AbstractText"):
            heading = data.get("Heading", q_clean)
            ddg_results.append(f"[{heading}]: {data['AbstractText'][:400]}")
            if data.get("AbstractURL"):
                ddg_results.append(f"Manba: {data['AbstractURL']}")

        for item in data.get("RelatedTopics", [])[:max_results]:
            if isinstance(item, dict) and item.get("Text"):
                ddg_results.append(f"- {item['Text'][:200]}")
    except Exception:
        pass

    # 2. DuckDuckGo HTML fallback (Google CAPTCHA ga tushmaslik uchun)
    if not ddg_results:
        try:
            url = f"https://html.duckduckgo.com/html/?q={quote(q_clean)}"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            }
            resp = requests.get(url, headers=headers, timeout=10)
            resp.encoding = "utf-8"
            snippets = re.findall(r'class="result__snippet"[^>]*>(.*?)</a>', resp.text, re.DOTALL)
            for s in snippets[:max_results]:
                clean = re.sub(r'<[^>]+>', '', s).strip()
                if len(clean) > 15:
                    ddg_results.append(f"- {clean[:300]}")
        except Exception:
            pass

    if ddg_results:
        sections.append(f"[INTERNET QIDIRUVI: '{q_clean}']\n" + "\n".join(ddg_results))

    return "\n\n".join(sections)