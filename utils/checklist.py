"""Sessiya oldidan tekshiruv ro'yxati va AI uchun kitob qoidalari matni (sof funksiyalar).

Manba: SMC darslikning "savdo rejasi" va "psixologiya" bo'limlari: har sessiya oldidan
uyqu/kayfiyat/yangilikni tekshirish, FOMO dan saqlanish, risk <= 1%, korrelyatsiyali
juftliklarni birga ochmaslik. "Kuniga 2 ta SL dan keyin to'xtash" va jurnal kitobda aniq
yozilmagan: bular bot intizomi uchun qo'shilgan qoidalar (`risk.max_daily_losses`).
"""

from datetime import datetime
from typing import Dict, Optional, Tuple

from utils.sessions import killzone_age_minutes

_SESSION_NAMES = {
    "london_killzone": "London",
    "ny_killzone": "NY",
}

DEFAULT_REMINDER_WINDOW_MIN = 15


def _clean(value) -> str:
    """Telegram HTML ni buzmasligi uchun '<' va '>' ni olib tashlaydi."""
    return (
        str(value if value is not None else "")
        .replace("<", "")
        .replace(">", "")
        .strip()
    )


def due_reminder(
    now_utc: Optional[datetime], cfg: Optional[Dict], last_sent: Dict[str, str]
) -> Optional[Tuple[str, str]]:
    """Hozir eslatma yuborish kerakmi? (zona, kun_kaliti) yoki None.

    Faqat sessiya filtri yoqilgan bo'lsa, killzone boshlanganidan keyingi dastlabki
    ``session.reminder_window_min`` (sukut 15) daqiqada, kuniga har zona uchun bir marta,
    dam olish kunlari yubormaydi. Chaqiruvchi yuborgach ``last_sent[zona] = kun_kaliti`` qo'yadi.
    """
    scfg = (cfg or {}).get("session") or {}
    if not scfg.get("enabled", False) or not scfg.get("reminders", True):
        return None
    hit = killzone_age_minutes(now_utc, cfg)
    if hit is None:
        return None
    zone, age, local = hit
    if local.weekday() >= 5:
        return None
    try:
        window = float(scfg.get("reminder_window_min", DEFAULT_REMINDER_WINDOW_MIN))
    except (TypeError, ValueError):
        window = DEFAULT_REMINDER_WINDOW_MIN
    if age > window:
        return None
    day_key = local.strftime("%Y-%m-%d")
    if (last_sent or {}).get(zone) == day_key:
        return None
    return zone, day_key


def pre_session_text(zone: str) -> str:
    """Telegram (HTML) uchun sessiya oldidan tekshiruv ro'yxati."""
    name = _SESSION_NAMES.get(zone, "Savdo")
    return (
        f"📋 <b>{name} killzone boshlandi: savdodan oldin tekshiring</b>\n\n"
        "1. Uyqu va kayfiyat yaxshimi? Zararni qaytarish, FOMO yoki ochko'zlik hissi yo'qmi?\n"
        "2. Iqtisodiy kalendar: bugun 2-3 yulduzli yangilik bormi? Yangilikka yaqin kirmang.\n"
        "3. Kunlik yo'nalish (bias): oxirgi likvidlik olinishi, qarshi likvidlik, premium/discount.\n"
        "4. Risk: har savdoda kapitalning 1% i (maksimum 2%). SL har doim qo'yilgan bo'lsin.\n"
        "5. Kuniga 2 ta Stop-Loss bo'lsa to'xtang. Sababini jurnalga yozing.\n"
        "6. Korrelyatsiya: o'xshash juftliklarni (EURUSD va GBPUSD) birga ochmang.\n"
        "7. Savdo qilmaslik ham operatsiya: setup aniq bo'lmasa kuting.\n\n"
        "<i>Bu eslatma; moliyaviy maslahat emas.</i>"
    )


def ai_book_context(info: Dict) -> str:
    """AI baholash so'roviga qo'shiladigan kitob qoidalari va joriy holat (oddiy matn)."""
    info = info or {}
    session = _clean(info.get("session_label")) or "noma'lum"
    kill = "killzone ichida" if info.get("in_killzone") else "killzone tashqarisida"
    htf = _clean(info.get("htf_trend")) or "noma'lum"
    losses = info.get("losses_today")
    losses_text = _clean(losses) if losses is not None else "noma'lum"
    return (
        "KITOB QOIDALARI (SMC darslik, Fibo+Engulfing, Simple Trading Book) bo'yicha tekshiring:\n"
        "1) Trend bilan savdo (yuqori taymfreym yo'nalishi). Trendga qarshi savdo faqat CHoCH dan keyin va qisqa maqsad bilan.\n"
        "2) BUY discount zonada (50% dan past), SELL premium zonada (50% dan yuqori).\n"
        "3) Likvidlik olinishi (sweep) yoki BOS/CHoCH tasdig'i bor; sinish tana yopilishi bilan.\n"
        "4) POI: Order Block yoki FVG; narx POI ga QAYTGANDA, tasdiqlovchi sham bilan kirish.\n"
        "5) SL swing/POI dan narida (spredni hisobga olib), TP1 gacha RR kamida 1:1.5.\n"
        "6) Sessiya: killzone (London 10-14, NY 17-20 Toshkent). Osiyo sessiyasi va soxta tushlikda katta savdo yo'q.\n"
        "7) Yangilik, FOMO va qasos savdosi belgilari yo'q.\n"
        f"Joriy holat: sessiya = {session} ({kill}); yuqori taymfreym trendi = {htf}; "
        f"bugungi zararlar soni = {losses_text}.\n"
        "Muhim qoida(lar) buzilgan bo'lsa RAD ETING va qaysi qoida buzilganini yozing. "
        "Bu moliyaviy maslahat emas."
    )
