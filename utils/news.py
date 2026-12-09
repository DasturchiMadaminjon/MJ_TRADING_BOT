import aiohttp
import asyncio
import html
import os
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


class NewsWatcher:
    def __init__(self, config):
        self.cfg = config
        self.news_url = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
        self.last_notified = []

    async def fetch_news(self):
        proxy = "http://proxy.server:3128" if "PYTHONANYWHERE_DOMAIN" in os.environ else None
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.news_url, proxy=proxy) as resp:
                    if resp.status == 200:
                        return await resp.json()
        except Exception as e:
            print(f"DEBUG: News fetch error: {e}")
        return []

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