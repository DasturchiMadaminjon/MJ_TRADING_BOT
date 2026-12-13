"""Spread tekshiruvi (sof funksiyalar, MetaTrader5 ga bog'liq emas).

Muammo: MT5 ``symbol_info.spread`` POINT da beriladi. Forex uchun "pip" =
10 point, shuning uchun bitta pip limiti (masalan 3.5 pip) forex va oltinga
mos keladi. Lekin BTC/ETH/SOL kabi kripto va indekslarda 1 point = $0.01,
shuning uchun $40 spread (4000 point) "4000 pip" bo'lib ko'rinib, har bir
kripto signalni bloklardi.

Qoida:
    forex, metal  -> eski mantiq: pip (limit ``mt5_max_spread_pips``).
    crypto, other -> spread NARXI SL masofasining ulushi sifatida baholanadi
                     (limit ``mt5_max_spread_sl_pct``, standart 10%).
                     SL noma'lum bo'lsa: spread narxning ulushi sifatida
                     (``max_price_pct``, standart 0.5%).

Ma'lumot yaroqsiz bo'lsa (spread yo'q, point 0) savdo BLOKLANMAYDI: noaniq
ma'lumot bilan signalni rad etish xavfli emas, lekin bekorga rad etish zarar.
"""

import math
import re
from dataclasses import dataclass
from typing import Any, Optional

DEFAULT_MAX_PIPS = 3.5
DEFAULT_MAX_SL_PCT = 10.0
DEFAULT_MAX_PRICE_PCT = 0.5

_FOREX_CCY = frozenset(
    "USD EUR GBP JPY CHF CAD AUD NZD SEK NOK DKK PLN CZK HUF TRY ZAR MXN SGD HKD "
    "CNH ILS THB".split()
)
_METAL_PREFIX = ("XAU", "XAG", "XPT", "XPD", "GOLD", "SILVER")
_CRYPTO_BASE = frozenset(
    "BTC ETH SOL XRP LTC ADA DOT BNB TRX XLM BCH UNI ATOM EOS DOGE AVAX LINK MATIC "
    "SHIB DASH".split()
)


@dataclass(frozen=True)
class SpreadVerdict:
    """Spread tekshiruvi natijasi.

    value/limit: forex va metalda pip, boshqalarda foiz (SL yoki narxga nisbatan).
    spread_price: spread narx birligida (BTC uchun dollar). message: bloklanganda sabab.
    """

    ok: bool
    kind: str
    value: float
    limit: float
    spread_price: float
    message: str = ""


def classify_symbol(symbol: str) -> str:
    """'forex' | 'metal' | 'crypto' | 'other'.

    Broker qo'shimchalari (m, #, .a) e'tiborsiz.
    """
    s = re.sub(r"[^A-Za-z0-9]", "", str(symbol or "")).upper()
    if not s:
        return "other"
    if s.startswith(_METAL_PREFIX):
        return "metal"
    if s[:3] in _CRYPTO_BASE or s[:4] in _CRYPTO_BASE:
        return "crypto"
    if s[:3] in _FOREX_CCY and s[3:6] in _FOREX_CCY:
        return "forex"
    return "other"


def parse_limit(raw: Any, default: float) -> float:
    """DB dagi limit qiymatini o'qiydi. Noto'g'ri, nol yoki manfiy bo'lsa — standart."""
    try:
        value = float(str(raw).strip().replace(",", "."))
    except (TypeError, ValueError):
        return default
    if not math.isfinite(value) or value <= 0:
        return default
    return value


def _pip_factor(kind: str, symbol: str, digits: int) -> float:
    """1 pip necha point: 3 va 5 xonali narxda 10, oltin/kumush 2 xonada ham 10."""
    if digits in (3, 5):
        return 10.0
    if kind == "metal" and digits == 2:
        return 10.0
    return 1.0


def evaluate_spread(
    symbol: str,
    digits: int,
    point: float,
    spread_points: Optional[float],
    price: float,
    sl_distance: Optional[float],
    max_pips: float = DEFAULT_MAX_PIPS,
    max_sl_pct: float = DEFAULT_MAX_SL_PCT,
    max_price_pct: float = DEFAULT_MAX_PRICE_PCT,
) -> SpreadVerdict:
    """Joriy spread ruxsat etilgan chegarada ekanini baholaydi."""
    kind = classify_symbol(symbol)
    try:
        sp_points = float(spread_points) if spread_points is not None else 0.0
    except (TypeError, ValueError):
        sp_points = 0.0
    point_f = float(point or 0.0)
    spread_price = sp_points * point_f if point_f > 0 else 0.0

    if kind in ("forex", "metal"):
        if sp_points <= 0:
            return SpreadVerdict(True, kind, 0.0, max_pips, spread_price)
        pips = round(sp_points / _pip_factor(kind, symbol, int(digits)), 2)
        if pips <= max_pips:
            return SpreadVerdict(True, kind, pips, max_pips, spread_price)
        msg = (
            f"Spread juda katta: <b>{pips}</b> pip (limit: {max_pips} pip). "
            "Savdo bloklandi."
        )
        return SpreadVerdict(False, kind, pips, max_pips, spread_price, msg)

    # kripto va indekslar: pip emas, narx ulushi
    if sp_points <= 0 or spread_price <= 0:
        return SpreadVerdict(True, kind, 0.0, max_sl_pct, spread_price)

    if sl_distance is not None and sl_distance > 0:
        pct = spread_price / float(sl_distance) * 100.0
        limit, base = max_sl_pct, "SL masofasining"
    elif price and price > 0:
        pct = spread_price / float(price) * 100.0
        limit, base = max_price_pct, "narxning"
    else:
        return SpreadVerdict(True, kind, 0.0, max_sl_pct, spread_price)

    if pct <= limit:
        return SpreadVerdict(True, kind, round(pct, 3), limit, spread_price)
    msg = (
        f"Spread juda katta: <b>${spread_price:g}</b> = <b>{pct:.2f}%</b> {base} "
        f"(limit: {limit:g}%). Savdo bloklandi."
    )
    return SpreadVerdict(False, kind, round(pct, 3), limit, spread_price, msg)
