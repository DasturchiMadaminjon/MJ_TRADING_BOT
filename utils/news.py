import aiohttp
import asyncio
import html
import os
import re
import time
from datetime import datetime, timezone, timedelta

UZB_TZ = timezone(timedelta(hours=5))

CURRENCY_PAIRS_MAP = {
    "CAD": (
        ["USDCAD", "EURCAD", "GBPCAD", "CADJPY", "AUDCAD", "NZDCAD", "CADCHF"],
        ["XAUUSD", "EURUSD", "GBPUSD", "USDJPY", "BTCUSDT"],
    ),
    "USD": (
        ["EURUSD", "GBPUSD", "USDJPY", "USDCAD", "USDCHF", "AUDUSD", "NZDUSD", "XAUUSD"],
        ["EURGBP", "EURJPY", "GBPJPY", "AUDNZD"],
    ),
    "EUR": (
        ["EURUSD", "EURGBP", "EURJPY", "EURCAD", "EURAUD", "EURCHF", "EURNZD"],
        ["USDCAD", "USDJPY", "AUDUSD", "BTCUSDT"],
    ),
    "GBP": (
        ["GBPUSD", "EURGBP", "GBPJPY", "GBPCAD", "GBPAUD", "GBPCHF", "GBPNZD"],
        ["USDCAD", "USDJPY", "AUDUSD", "BTCUSDT"],
    ),
    "JPY": (
        ["USDJPY", "EURJPY", "GBPJPY", "CADJPY", "AUDJPY", "NZDJPY", "CHFJPY"],
        ["EURUSD", "GBPUSD", "USDCAD", "XAUUSD"],
    ),
    "AUD": (
        ["AUDUSD", "EURAUD", "GBPAUD", "AUDCAD", "AUDJPY", "AUDNZD", "AUDCHF"],
        ["EURUSD", "GBPUSD", "USDCAD", "USDJPY"],
    ),
    "NZD": (
        ["NZDUSD", "EURNZD", "GBPNZD", "NZDCAD", "NZDJPY", "AUDNZD", "NZDCHF"],
        ["EURUSD", "GBPUSD", "USDCAD", "USDJPY"],
    ),
    "CHF": (
        ["USDCHF", "EURCHF", "GBPCHF", "CADCHF", "CHFJPY", "AUDCHF", "NZDCHF"],
        ["EURUSD", "GBPUSD", "USDCAD", "XAUUSD"],
    ),
}


def symbol_currencies(symbol) -> set:
    """Instrumentga ta'sir qiladigan valyutalar: 'EUR/USD' -> {EUR, USD}.

    Kripto uchun USDT/USDC -> USD, 'GOLD' -> {XAU, USD}. Tanib bo'lmasa {USD}.
    """
    s = re.sub(r"[^A-Z/]", "", str(symbol or "").upper())
    if s == "GOLD":
        return {"XAU", "USD"}
    if "/" in s:
        parts = [p for p in s.split("/") if p]
        if len(parts) != 2:
            return {"USD"}
        base, quote = parts
    elif len(s) == 6:
        base, quote = s[:3], s[3:]
    elif len(s) > 4 and s.endswith(("USDT", "USDC")):
        base, quote = s[:-4], "USD"
    elif len(s) > 3 and s.endswith("USD"):
        base, quote = s[:-3], "USD"
    else:
        return {"USD"}
    if quote in ("USDT", "USDC", "BUSD"):
        quote = "USD"
    return {base, quote}


class NewsWatcher:
    CACHE_TTL_SEC = 600       # kalendar kamdan-kam o'zgaradi
    RETRY_BACKOFF_SEC = 60    # xatodan keyin shuncha vaqt qayta urinmaymiz
    FETCH_TIMEOUT_SEC = 10    # aiohttp sukut bo'yicha 300 s kutadi: skanerni qotirib qo'yardi

    def __init__(self, config):
        self.cfg = config
        self.news_url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
        self.last_notified = []
        self._clock = time.monotonic
        self._cache = None
        self._cache_at = 0.0
        self._retry_after = 0.0

    async def fetch_news(self):
        now = self._clock()
        if self._cache is not None and now - self._cache_at < self.CACHE_TTL_SEC:
            return self._cache
        if now < self._retry_after:
            return self._cache or []
        proxy = "http://proxy.server:3128" if "PYTHONANYWHERE_DOMAIN" in os.environ else None
        try:
            timeout = aiohttp.ClientTimeout(total=self.FETCH_TIMEOUT_SEC)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(self.news_url, proxy=proxy) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        if isinstance(data, list):
                            self._cache, self._cache_at = data, now
                            return data
                    else:
                        print(f"DEBUG: News fetch status: {resp.status}")
        except Exception as e:
            print(f"DEBUG: News fetch error: {e}")
        self._retry_after = now + self.RETRY_BACKOFF_SEC
        return self._cache or []

    async def blocking_events(self, symbol, now=None, before_min=None, after_min=None):
        """Shu instrumentga hozir ta'sir qiladigan yuqori ta'sirli yangiliklar.

        check_upcoming_news() dan farqi: u har hodisani FAQAT BIR MARTA qaytaradi
        (ogohlantirish uchun), shuning uchun filtr sifatida ishlamaydi. Bu metod
        holatsiz: oyna ichida bo'lgan har chaqiruvda qaytaradi.
        """
        news_cfg = (self.cfg or {}).get('news') or {}
        if not news_cfg.get('block_signals', True):
            return []
        before = float(news_cfg.get('block_before_min', 30) if before_min is None else before_min)
        after = float(news_cfg.get('block_after_min', 15) if after_min is None else after_min)
        now = now or datetime.now(timezone.utc)
        currencies = symbol_currencies(symbol)
        found = []
        for item in await self.fetch_news() or []:
            if not isinstance(item, dict) or item.get('impact') != 'High':
                continue
            country = str(item.get('country') or '').strip().upper()
            if country not in ('ALL', 'GLOBAL') and country not in currencies:
                continue
            try:
                news_time = datetime.fromisoformat(item.get('date'))
                if news_time.tzinfo is None:
                    news_time = news_time.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            minutes_to = (news_time - now).total_seconds() / 60
            if -after <= minutes_to <= before:
                enriched = dict(item)
                enriched['country'] = country
                enriched['minutes_to'] = round(minutes_to, 1)
                found.append(enriched)
        return found

    async def check_upcoming_news(self):
        news_data = await self.fetch_news()
        upcoming = []
        now = datetime.now(timezone.utc)

        for item in news_data:
            if item.get('impact') == 'High':
                try:
                    date_str = item.get('date')
                    if not date_str:
                        continue

                    news_time = datetime.fromisoformat(date_str)
                    if news_time.tzinfo is None:
                        news_time = news_time.replace(tzinfo=timezone.utc)

                    diff = (news_time - now).total_seconds() / 60
                    if 0 <= diff <= 60:
                        event_title = (item.get('event') or item.get('title') or "Muhim iqtisodiy hodisa").strip()
                        country = (item.get('country') or "GLOBAL").strip().upper()
                        event_id = f"{country}_{event_title}_{date_str}"
                        if event_id not in self.last_notified:
                            enriched = dict(item)
                            enriched['country'] = country
                            enriched['event'] = event_title
                            enriched['date_uzb'] = news_time.astimezone(UZB_TZ).strftime('%d.%m.%Y %H:%M (UZT)')
                            enriched['link'] = item.get('url') or f"https://www.forexfactory.com/calendar?day={news_time.strftime('%b%d.%Y').lower()}"
                            upcoming.append(enriched)
                            self.last_notified.append(event_id)
                            if len(self.last_notified) > 50:
                                self.last_notified.pop(0)
                except Exception:
                    continue

        return upcoming

    @staticmethod
    def format_news_alert(news: dict) -> str:
        country = html.escape(str(news.get('country') or 'GLOBAL').upper())
        event_name = html.escape(str(news.get('event') or news.get('title') or "Muhim iqtisodiy hodisa"))
        raw_date = str(news.get('date') or '')
        uzb_date = news.get('date_uzb') or ''
        if not uzb_date and raw_date:
            try:
                dt = datetime.fromisoformat(raw_date)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                uzb_date = dt.astimezone(UZB_TZ).strftime('%d.%m.%Y %H:%M (UZT)')
            except Exception:
                uzb_date = ''
        time_line = f"{html.escape(raw_date)}" + (f" | 🇺🇿 <b>{html.escape(uzb_date)}</b>" if uzb_date else "")
        link = html.escape(str(news.get('link') or news.get('url') or "https://www.forexfactory.com/calendar"))

        affected, unaffected = CURRENCY_PAIRS_MAP.get(
            country,
            ([f"{country} juftliklari"], ["XAUUSD", "BTCUSDT"])
        )
        aff_str = ", ".join(affected)
        unaff_str = ", ".join(unaffected)

        return (
            f"🚨 <b>MUHIM IQTISODIY YANGILIK!</b>\n\n"
            f"🌍 Davlat: <b>{country}</b>\n"
            f"📢 Hodisa: <b>{event_name}</b>\n"
            f"⚠️ Daraja: High Impact\n"
            f"⏰ Vaqt: {time_line}\n"
            f"🔗 Manba: <a href=\"{link}\">Hodisani ko'rish</a>\n\n"
            f"📊 <b>Ta'sir qiladigan juftliklar:</b> {aff_str}\n"
            f"🛡 <b>Bevosita ta'siri yo'q juftliklar:</b> {unaff_str}\n\n"
            f"📌 <b>Ochilgan bitimlar bo'yicha eslatma:</b>\n"
            f"• Yangi {country} bitimini ochmang.\n"
            f"• Foydadagi {country} bitimlari: Stop-Loss ni kirish nuqtasiga (<b>Breakeven</b>) ko'taring yoki foydaning bir qismini yoping.\n"
            f"• Zarardagi yoki SL yaqin bitimlar: Stop-Loss narxga juda yaqin bo'lsa, yangilik spayki urib ketmasligi uchun oldindan yopib qo'ying."
        )