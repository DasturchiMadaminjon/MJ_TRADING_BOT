"""Sessiya / killzone filtri (sof funksiyalar, tarmoq va bazaga bog'liq emas).

Manba: WincAlgo-killzone fayli va SMC darslikning "sessiyalar" bo'limi.

* Osiyo sessiyasi: bozor yonlama, likvidlik yig'iladi -> KATTA savdoga kirmaslik.
* London killzone (Toshkent 10:00-14:00): Osiyo high/low sweep qilinadi, kunlik yo'nalish boshlanadi.
* NY killzone (Toshkent 17:00-20:00): London trendining davomi yoki keskin Reversal.
* London "soxta tushlik" (NY ochilishidan ~1 soat oldin): soxta zonalar hosil bo'ladi.

Sozlamalar (``settings.yaml`` -> ``session:``), hammasi ixtiyoriy:

    session:
      enabled: true            # false/yo'q = filtr o'chiq (avvalgi xatti-harakat)
      mode: block              # block | warn | off   (forex/oltin uchun)
      crypto_mode: warn        # kripto 24/7: sukut bo'yicha faqat ogohlantirish
      utc_offset_hours: 5      # Toshkent
      killzones:               # berilmasa: London 10-14, NY 17-20 (Toshkent)
        - {name: london_killzone, start: "10:00", end: "14:00"}

Eski ``london_start/ny_start`` kalitlari bu modulda O'QILMAYDI (ular killzone emas,
uzun sessiya chegaralari edi va hech qayerda ishlatilmagan).
"""

from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

DEFAULT_UTC_OFFSET = 5  # Toshkent (UZT)

DEFAULT_KILLZONES = [
    {"name": "london_killzone", "start": "10:00", "end": "14:00"},
    {"name": "ny_killzone", "start": "17:00", "end": "20:00"},
]
# Killzone bo'lmagan, lekin nomlangan oraliqlar (faqat tavsif va sabab uchun)
_OTHER_ZONES = [
    {"name": "asian", "start": "05:00", "end": "10:00"},
    {"name": "london_lunch", "start": "16:00", "end": "17:00"},
]

_CRYPTO_BASES = {
    "BTC",
    "ETH",
    "SOL",
    "XRP",
    "AVAX",
    "BNB",
    "ADA",
    "DOGE",
    "DOT",
    "LINK",
    "LTC",
    "TRX",
    "MATIC",
}

_LABELS = {
    "london_killzone": "London killzone",
    "ny_killzone": "NY killzone",
    "asian": "Osiyo sessiyasi",
    "london_lunch": "London 'soxta tushlik'",
    "off_hours": "Killzone tashqarisi",
}

_NOTES = {
    "asian": (
        "Osiyo sessiyasi: bozor yonlama, likvidlik (stoplar) yig'iladi. "
        "Katta savdoga kirmang; London killzone (10:00-14:00 UZT) ni kuting."
    ),
    "london_lunch": (
        "London 'soxta tushlik' oynasi (NY ochilishidan oldin): soxta zonalar va "
        "aldamchi harakatlar paydo bo'ladi. NY killzone (17:00 UZT) ni kuting."
    ),
    "off_hours": (
        "Killzone tashqarisi: volatillik past, setup ishonchsiz. "
        "London (10:00-14:00) yoki NY (17:00-20:00) UZT ni kuting."
    ),
    "london_killzone": (
        "London killzone: Osiyo high/low sweep qilinishini va kunlik yo'nalish boshlanishini kuzating."
    ),
    "ny_killzone": (
        "NY killzone: London trendining davomi yoki keskin Reversal bo'lishi mumkin."
    ),
}


def _parse_hhmm(raw) -> Optional[int]:
    """'HH:MM' -> kun boshidan daqiqalar. Noto'g'ri bo'lsa None."""
    try:
        hh, mm = str(raw).strip().split(":")
        h, m = int(hh), int(mm)
    except (ValueError, AttributeError):
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return h * 60 + m


def _inside(minute: int, start: int, end: int) -> bool:
    """Boshi kiradi, oxiri kirmaydi; yarim kechadan o'tuvchi oynani ham tushunadi."""
    if start == end:
        return False
    if start < end:
        return start <= minute < end
    return minute >= start or minute < end


def _windows(raw, fallback: List[Dict]) -> List[Tuple[str, int, int]]:
    """Sozlamadagi ro'yxatni (nom, boshi, oxiri) ga aylantiradi; xato bo'lsa fallback."""

    def convert(items) -> Optional[List[Tuple[str, int, int]]]:
        out = []
        if not isinstance(items, list) or not items:
            return None
        for item in items:
            if not isinstance(item, dict):
                return None
            start, end = _parse_hhmm(item.get("start")), _parse_hhmm(item.get("end"))
            name = str(item.get("name") or "").strip()
            if start is None or end is None or not name:
                return None
            out.append((name, start, end))
        return out

    return convert(raw) or convert(fallback) or []


def _offset_hours(cfg: Dict) -> float:
    try:
        return float(cfg.get("utc_offset_hours", DEFAULT_UTC_OFFSET))
    except (TypeError, ValueError):
        return float(DEFAULT_UTC_OFFSET)


def _local(now_utc: Optional[datetime], cfg: Dict) -> datetime:
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone(timedelta(hours=_offset_hours(cfg))))


def classify_session(now_utc: Optional[datetime], cfg: Optional[Dict] = None) -> Dict:
    """Berilgan paytning sessiya zonasini aniqlaydi.

    Qaytadi: {'zone', 'in_killzone', 'label', 'uzt' ('HH:MM' mahalliy vaqt)}.
    """
    scfg = (cfg or {}).get("session") or {}
    local = _local(now_utc, scfg)
    minute = local.hour * 60 + local.minute

    zone: Optional[str] = None
    in_kill = False
    for name, start, end in _windows(scfg.get("killzones"), DEFAULT_KILLZONES):
        if _inside(minute, start, end):
            zone, in_kill = name, True
            break
    if zone is None:
        for name, start, end in _windows(None, _OTHER_ZONES):
            if _inside(minute, start, end):
                zone = name
                break
    if zone is None:
        zone = "off_hours"
    return {
        "zone": zone,
        "in_killzone": in_kill,
        "label": _LABELS.get(zone, zone),
        "uzt": local.strftime("%H:%M"),
    }


def killzone_age_minutes(
    now_utc: Optional[datetime], cfg: Optional[Dict] = None
) -> Optional[Tuple[str, int, datetime]]:
    """Killzone ichida bo'lsa (zona, boshlanganiga necha daqiqa, mahalliy vaqt), aks holda None."""
    scfg = (cfg or {}).get("session") or {}
    local = _local(now_utc, scfg)
    minute = local.hour * 60 + local.minute
    for name, start, end in _windows(scfg.get("killzones"), DEFAULT_KILLZONES):
        if _inside(minute, start, end):
            return name, (minute - start) % (24 * 60), local
    return None


def is_crypto_symbol(symbol: str) -> bool:
    sym = str(symbol or "").upper().replace(" ", "")
    if "USDT" in sym:
        return True
    base = sym.replace("-", "/").split("/")[0]
    return base in _CRYPTO_BASES


def _mode(raw, default: str) -> str:
    text = str(raw if raw is not None else default).strip().lower()
    if text in ("off", "warn"):
        return text
    return "block"


def session_verdict(
    symbol: str, now_utc: Optional[datetime], cfg: Optional[Dict] = None
) -> Tuple[bool, str, str]:
    """(ruxsat, zona, izoh). Izoh Telegram/AI uchun o'zbekcha qisqa matn.

    Filtr o'chiq (``session.enabled`` yo'q/false) bo'lsa har doim ruxsat va izoh bo'sh.
    Kripto (24/7) sukut bo'yicha faqat ogohlantiriladi (``crypto_mode``).
    """
    scfg = (cfg or {}).get("session") or {}
    info = classify_session(now_utc, cfg)
    zone = info["zone"]
    if not scfg.get("enabled", False):
        return True, zone, ""

    crypto = is_crypto_symbol(symbol)
    mode = (
        _mode(scfg.get("crypto_mode"), "warn")
        if crypto
        else _mode(scfg.get("mode"), "block")
    )
    if mode == "off":
        return True, zone, ""

    note = _NOTES.get(zone, "")
    if info["in_killzone"]:
        return True, zone, f"{info['label']} ({info['uzt']} UZT): {note}"

    reason = f"{info['label']} ({info['uzt']} UZT): {note}"
    if mode == "warn":
        return True, zone, f"⚠️ {reason}"
    return False, zone, reason
