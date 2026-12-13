"""Sham shakllari (sof funksiyalar; faqat open/high/low/close ustunlari kerak).

Manba: Simple Trading Book (yutuvchi sham, bolg'a, tong/oqshom yulduzi, uch askar/qarg'a,
doji) va Fibo+Engulfing kitobi (yutuvchi sham: ikkinchi tana oldingisini qamraydi;
qat'iy variantda soyalarni ham).

Hammasi oxirgi (yoki ``idx`` bo'yicha) shamga qaraydi va FAQAT Python ``bool`` qaytaradi.
Bu shakllar o'zi signal emas: ular kontekstda (zona, struktura) tasdiqlovchi sham sifatida
ishlatiladi.
"""

from typing import Dict, List

import pandas as pd


def _c(df: pd.DataFrame, pos: int):
    """(open, high, low, close) float lar; pos manfiy yoki musbat indeks."""
    row = df.iloc[pos]
    return (
        float(row["open"]),
        float(row["high"]),
        float(row["low"]),
        float(row["close"]),
    )


def _have(df: pd.DataFrame, idx: int, count: int) -> bool:
    """idx-sham va undan oldingi count-1 ta sham mavjudmi."""
    n = len(df)
    pos = idx if idx >= 0 else n + idx
    return 0 <= pos < n and pos - (count - 1) >= 0


def _abs_pos(df: pd.DataFrame, idx: int) -> int:
    return idx if idx >= 0 else len(df) + idx


def is_bullish_engulfing(df: pd.DataFrame, idx: int = -1, full: bool = False) -> bool:
    """Oldingi ayiq sham tanasini ko'tarilgan sham tanasi qamraydi.

    full=True: soyalarni ham (oldingi shamning high-low oralig'i) qamraydi (kitobdagi qat'iy variant).
    """
    if not _have(df, idx, 2):
        return False
    p = _abs_pos(df, idx)
    po, ph, pl, pc = _c(df, p - 1)
    co, ch, cl, cc = _c(df, p)
    if not (pc < po and cc > co):
        return False
    if full:
        return bool(co <= pl and cc >= ph)
    return bool(co <= pc and cc >= po)


def is_bearish_engulfing(df: pd.DataFrame, idx: int = -1, full: bool = False) -> bool:
    if not _have(df, idx, 2):
        return False
    p = _abs_pos(df, idx)
    po, ph, pl, pc = _c(df, p - 1)
    co, ch, cl, cc = _c(df, p)
    if not (pc > po and cc < co):
        return False
    if full:
        return bool(co >= ph and cc <= pl)
    return bool(co >= pc and cc <= po)


def _parts(o: float, h: float, lo: float, c: float):
    rng = h - lo
    body = abs(c - o)
    lower = min(o, c) - lo
    upper = h - max(o, c)
    return rng, body, lower, upper


def is_hammer(df: pd.DataFrame, idx: int = -1) -> bool:
    """Uzun pastki soya (tanadan kamida 2 baravar), kichik tana yuqorida."""
    if not _have(df, idx, 1):
        return False
    rng, body, lower, upper = _parts(*_c(df, _abs_pos(df, idx)))
    if rng <= 0:
        return False
    return bool(
        lower >= 2 * body
        and lower >= 0.6 * rng
        and upper <= 0.25 * rng
        and body <= 0.35 * rng
    )


def is_shooting_star(df: pd.DataFrame, idx: int = -1) -> bool:
    """Uzun yuqori soya, kichik tana pastda."""
    if not _have(df, idx, 1):
        return False
    rng, body, lower, upper = _parts(*_c(df, _abs_pos(df, idx)))
    if rng <= 0:
        return False
    return bool(
        upper >= 2 * body
        and upper >= 0.6 * rng
        and lower <= 0.25 * rng
        and body <= 0.35 * rng
    )


def is_doji(df: pd.DataFrame, idx: int = -1) -> bool:
    """Ikkilanish shami: tana diapazonning 10% idan kam."""
    if not _have(df, idx, 1):
        return False
    rng, body, _, _ = _parts(*_c(df, _abs_pos(df, idx)))
    return bool(rng > 0 and body <= 0.1 * rng)


def _star(df: pd.DataFrame, idx: int, bullish: bool) -> bool:
    if not _have(df, idx, 3):
        return False
    p = _abs_pos(df, idx)
    o1, h1, l1, c1 = _c(df, p - 2)
    o2, h2, l2, c2 = _c(df, p - 1)
    o3, h3, l3, c3 = _c(df, p)
    rng1, body1, _, _ = _parts(o1, h1, l1, c1)
    rng2, body2, _, _ = _parts(o2, h2, l2, c2)
    if rng1 <= 0 or body1 < 0.5 * rng1:  # birinchi sham katta tanali bo'lsin
        return False
    if body2 > 0.3 * body1 or (rng2 > 0 and body2 > 0.4 * rng2):  # o'rtadagisi kichik
        return False
    mid1 = (o1 + c1) / 2.0
    if bullish:
        return bool(c1 < o1 and max(o2, c2) <= c1 and c3 > o3 and c3 > mid1)
    return bool(c1 > o1 and min(o2, c2) >= c1 and c3 < o3 and c3 < mid1)


def is_morning_star(df: pd.DataFrame, idx: int = -1) -> bool:
    return _star(df, idx, bullish=True)


def is_evening_star(df: pd.DataFrame, idx: int = -1) -> bool:
    return _star(df, idx, bullish=False)


def _three(df: pd.DataFrame, idx: int, bullish: bool) -> bool:
    if not _have(df, idx, 3):
        return False
    p = _abs_pos(df, idx)
    candles = [_c(df, p - 2), _c(df, p - 1), _c(df, p)]
    for k, (o, h, l, c) in enumerate(candles):
        rng = h - l
        if rng <= 0 or abs(c - o) < 0.5 * rng:
            return False
        if bullish != (c > o):
            return False
        if k > 0:
            po, _, _, pc = candles[k - 1]
            lo, hi = min(po, pc), max(po, pc)
            if not (lo <= o <= hi):
                return False
            if bullish and c <= pc:
                return False
            if not bullish and c >= pc:
                return False
    return True


def is_three_soldiers(df: pd.DataFrame, idx: int = -1) -> bool:
    return _three(df, idx, bullish=True)


def is_three_crows(df: pd.DataFrame, idx: int = -1) -> bool:
    return _three(df, idx, bullish=False)


def detect_patterns(df: pd.DataFrame, idx: int = -1) -> Dict[str, object]:
    """{'bullish': [...], 'bearish': [...], 'indecision': bool} (oxirgi sham uchun)."""
    bullish: List[str] = []
    bearish: List[str] = []
    if is_bullish_engulfing(df, idx):
        bullish.append("Bullish Engulfing")
    if is_hammer(df, idx):
        bullish.append("Hammer")
    if is_morning_star(df, idx):
        bullish.append("Morning Star")
    if is_three_soldiers(df, idx):
        bullish.append("Three White Soldiers")
    if is_bearish_engulfing(df, idx):
        bearish.append("Bearish Engulfing")
    if is_shooting_star(df, idx):
        bearish.append("Shooting Star")
    if is_evening_star(df, idx):
        bearish.append("Evening Star")
    if is_three_crows(df, idx):
        bearish.append("Three Black Crows")
    return {"bullish": bullish, "bearish": bearish, "indecision": is_doji(df, idx)}
