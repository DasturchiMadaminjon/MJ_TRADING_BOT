"""Webhook xavfsizligi: sirni tekshirish, signalni validatsiya qilish, eskirgan
signalni aniqlash.

Tashqaridan (internet) kelgan har qanday ma'lumot ishonchsiz hisoblanadi: bu yerdan
o'tmagan signal savdo menejeriga (va MT5 ga) yetib bormaydi.
"""

import hashlib
import hmac
import html
import math
import re
from typing import Any, Dict, Iterable, Optional

MAX_REASON_LEN = 200
DEFAULT_REASON = "Webhook TradingView Signal"
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")
_DIRECTIONS = {"buy": "buy", "long": "buy", "sell": "sell", "short": "sell"}
_CLOCK_SKEW_SEC = 5.0


class WebhookError(ValueError):
    """Webhook ma'lumoti yaroqsiz (xabarda aybdor maydon nomi bo'ladi)."""


def secret_matches(provided: Any, expected: str) -> bool:
    """Doimiy vaqtda taqqoslash. Sir sozlanmagan bo'lsa HECH QACHON mos kelmaydi."""
    if not expected:
        return False
    if isinstance(provided, bool) or not isinstance(provided, (str, int)):
        return False
    text = str(provided)
    if not text:
        return False
    # SHA-256 orqali: uzunlik farqi ham vaqtga ta'sir qilmaydi
    a = hashlib.sha256(text.encode("utf-8")).digest()
    b = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(a, b)


def _price(data: Dict[str, Any], key: str, raw: Any) -> float:
    if raw is None:
        raise WebhookError(f"{key} majburiy")
    if isinstance(raw, bool):
        raise WebhookError(f"{key} son bo'lishi kerak")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise WebhookError(f"{key} son bo'lishi kerak") from None
    if not math.isfinite(value) or value <= 0:
        raise WebhookError(f"{key} musbat, chekli son bo'lishi kerak")
    return value


def _clean_reason(raw: Any) -> str:
    text = _CONTROL_CHARS.sub("", str(raw) if raw else DEFAULT_REASON).strip()
    text = html.escape(text or DEFAULT_REASON)
    if len(text) > MAX_REASON_LEN:
        text = text[:MAX_REASON_LEN]
        amp = text.rfind("&")
        if amp != -1 and ";" not in text[amp:]:
            text = text[:amp]  # yarim qolgan HTML-entity ni kesib tashlaymiz
    return text


def validate_signal(data: Any, allowed_symbols: Iterable[Any]) -> Dict[str, Any]:
    """Webhook JSON'ini tekshirib, FAQAT ruxsat etilgan maydonlarni qaytaradi."""
    if not isinstance(data, dict):
        raise WebhookError("JSON obyekt (dict) kutilgan")

    raw_symbol = data.get("symbol")
    if not isinstance(raw_symbol, str):
        raise WebhookError("symbol matn bo'lishi kerak")
    wanted = raw_symbol.strip().upper()
    canonical = {
        s.strip().upper(): s.strip() for s in allowed_symbols if isinstance(s, str)
    }
    if wanted not in canonical:
        raise WebhookError("symbol ruxsat etilgan ro'yxatda yo'q")

    raw_dir = data.get("direction")
    direction = (
        _DIRECTIONS.get(raw_dir.strip().lower()) if isinstance(raw_dir, str) else None
    )
    if direction is None:
        raise WebhookError("direction 'buy' yoki 'sell' bo'lishi kerak")

    entry = _price(data, "entry", data.get("entry"))
    sl = _price(data, "sl", data.get("sl"))
    tp1_raw = data["tp1"] if "tp1" in data else data.get("tp")
    tp1 = _price(data, "tp1", tp1_raw)

    sign = 1 if direction == "buy" else -1
    if (entry - sl) * sign <= 0:
        raise WebhookError(
            "sl yo'nalishga mos emas (buy: sl < entry, sell: sl > entry)"
        )
    if (tp1 - entry) * sign <= 0:
        raise WebhookError(
            "tp1 yo'nalishga mos emas (buy: tp1 > entry, sell: tp1 < entry)"
        )

    targets: Dict[str, float] = {"tp1": tp1}
    for key in ("tp2", "tp3"):
        if data.get(key) is None:
            targets[key] = tp1
            continue
        value = _price(data, key, data.get(key))
        if (value - entry) * sign <= 0:
            raise WebhookError(f"{key} yo'nalishga mos emas")
        targets[key] = value

    return {
        "symbol": canonical[wanted],
        "direction": direction,
        "entry": entry,
        "sl": sl,
        "tp1": targets["tp1"],
        "tp2": targets["tp2"],
        "tp3": targets["tp3"],
        "reason": _clean_reason(data.get("reason")),
    }


def is_stale(
    received_at: Any, now: Optional[float] = None, max_age_sec: float = 300.0
) -> bool:
    """Navbatda uzoq turib qolgan (yoki vaqti noma'lum) signal ishonchsiz."""
    import time

    if isinstance(received_at, bool) or not isinstance(received_at, (int, float)):
        return True
    age = (time.time() if now is None else now) - float(received_at)
    return age > max_age_sec or age < -_CLOCK_SKEW_SEC
