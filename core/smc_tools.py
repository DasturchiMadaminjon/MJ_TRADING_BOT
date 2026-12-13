"""SMC vositalari (sof funksiyalar: tarmoq, baza, soat va tasodifiylikka bog'liq emas).

Kitoblar bilan bog'liqligi:

* ``pivot_flags`` / ``confirmed_pivots`` / ``market_structure`` / ``choch_flags``:
  SMC darslik, "struktura": HH+HL = o'suvchi, LH+LL = pasayuvchi; trendga qarshi savdo
  faqat CHoCH (qarama-qarshi tomondagi oxirgi pivotning sinishi) dan keyin.
* ``find_order_block``: Order Block = kuchli displacement (impuls) dan oldingi OXIRGI
  qarama-qarshi rangli sham. Yopilishi bilan buzilgan blok yaroqsiz; unga narx qaytib
  kirgan bo'lsa u "mitigated" (kitob: birinchi tegish xavfliroq, lekin tegmagan blok kuchliroq).
* ``fib_price``: fibo asbobi (0 = p0, 1 = p1); 1 dan katta daraja = kengayish (1.272, 1.618).
* ``pullback_setup``: kitobdagi kirish modeli: BOS -> narx 0.5-0.786 (discount/premium) ga
  QAYTADI -> tasdiqlovchi sham -> SL swingdan narida -> maqsadlar: oldingi swing, 1.272, 1.618.
* ``fibo_engulfing_setup``: Fibo+Engulfing kitobi (faqat SOTUV misollari berilgan, xarid
  tomoni uning ko'zgudagi aksi): yutuvchi sham, fibo 0 = swing high, fibo 1 = yutuvchi sham
  pasti, kirish zonasi 0.382-0.786, SL = fibo 0 (+ kichik bufer), TP1 = 1.272, TP2 = 1.618.

SELL tomoni BUY ning narx o'qini teskari aylantirilgan (manfiy) ko'rinishida hisoblanadi:
shunda ikki tomon aynan bir xil mantiqqa ega bo'ladi (testlar buni tekshiradi).
"""

import math
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from core.patterns import detect_patterns, is_bearish_engulfing

_BULL_TO_BEAR = {
    "Bullish Engulfing": "Bearish Engulfing",
    "Hammer": "Shooting Star",
    "Morning Star": "Evening Star",
    "Three White Soldiers": "Three Black Crows",
}


# ----------------------------------------------------------------------------------
# Asosiy yordamchilar
# ----------------------------------------------------------------------------------


def _valid_atr(atr) -> bool:
    try:
        return atr is not None and not math.isnan(float(atr)) and float(atr) > 0
    except (TypeError, ValueError):
        return False


def atr_value(df: pd.DataFrame, period: int = 14) -> float:
    """O'rtacha haqiqiy diapazon (ATR). Ma'lumot yetmasa 0.0."""
    if len(df) <= period:
        return 0.0
    prev_close = df["close"].shift()
    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - prev_close).abs(),
            (df["low"] - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    value = tr.rolling(period).mean().iloc[-1]
    return float(value) if pd.notna(value) else 0.0


def fib_price(p0: float, p1: float, level: float) -> float:
    """Fibo asbobi: 0 daraja = p0, 1 daraja = p1. level > 1: p1 dan keyingi kengayish."""
    return float(p0) + float(level) * (float(p1) - float(p0))


def _negate(df: pd.DataFrame) -> pd.DataFrame:
    """Narx o'qini teskari aylantiradi (BUY <-> SELL ko'zgusi)."""
    return pd.DataFrame(
        {
            "open": -df["open"].astype(float),
            "high": -df["low"].astype(float),
            "low": -df["high"].astype(float),
            "close": -df["close"].astype(float),
        }
    ).reset_index(drop=True)


def _unmirror(setup: Optional[Dict]) -> Optional[Dict]:
    """Ko'zgudagi BUY natijani SELL ga qaytaradi."""
    if setup is None:
        return None
    out = dict(setup)
    out["direction"] = "sell"
    for key in (
        "entry",
        "sl",
        "tp1",
        "tp2",
        "tp3",
        "leg_start",
        "leg_end",
        "fibo0",
        "fibo1",
    ):
        if key in out and out[key] is not None:
            out[key] = -float(out[key])
    out["patterns"] = [_BULL_TO_BEAR.get(p, p) for p in out.get("patterns", [])]
    ob = out.get("ob")
    if ob:
        out["ob"] = dict(ob, low=-ob["high"], high=-ob["low"])
    return out


# ----------------------------------------------------------------------------------
# Pivotlar, struktura, CHoCH
# ----------------------------------------------------------------------------------


def pivot_flags(df: pd.DataFrame, n: int) -> Tuple[pd.Series, pd.Series]:
    """ph[i] True <=> (i - n)-sham ikki tomonida n tadan shamdan baland va i-shamda tasdiqlanadi.

    Oyna faqat i-shamda tugaydi (kelajak yo'q): yangi sham eski pivotni o'zgartirmaydi.
    """
    ph = df["high"].shift(n) == df["high"].rolling(window=2 * n + 1).max()
    pl = df["low"].shift(n) == df["low"].rolling(window=2 * n + 1).min()
    return ph.fillna(False).astype(bool), pl.fillna(False).astype(bool)


def confirmed_pivots(
    df: pd.DataFrame, n: int
) -> Tuple[List[Tuple[int, float]], List[Tuple[int, float]]]:
    """Tasdiqlangan pivot high/low lar: [(sham o'rni, narx), ...] (eskidan yangiga)."""
    ph, pl = pivot_flags(df, n)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    hi = [
        (int(i - n), float(highs[i - n]))
        for i in np.flatnonzero(ph.to_numpy())
        if i - n >= 0
    ]
    lo = [
        (int(i - n), float(lows[i - n]))
        for i in np.flatnonzero(pl.to_numpy())
        if i - n >= 0
    ]
    return hi, lo


def market_structure(df: pd.DataFrame, n: int = 5) -> str:
    """'bullish' (HH+HL) | 'bearish' (LH+LL) | 'range' (aralash yoki pivot yetmaydi)."""
    highs, lows = confirmed_pivots(df, n)
    if len(highs) < 2 or len(lows) < 2:
        return "range"
    hh = highs[-1][1] > highs[-2][1]
    hl = lows[-1][1] > lows[-2][1]
    lh = highs[-1][1] < highs[-2][1]
    ll = lows[-1][1] < lows[-2][1]
    if hh and hl:
        return "bullish"
    if lh and ll:
        return "bearish"
    return "range"


def choch_flags(df: pd.DataFrame, n: int = 5) -> Dict[str, object]:
    """CHoCH: oldingi struktura QARSHI tomonga qarab, joriy sham oxirgi pivotni yopilish bilan sindirdi.

    pasayuvchi struktura + yopilish oxirgi pivot high dan yuqori  -> choch_up
    o'suvchi struktura   + yopilish oxirgi pivot low dan past     -> choch_down
    (Trend yo'nalishidagi sinish CHoCH emas, BOS.)
    """
    highs, lows = confirmed_pivots(df, n)
    structure = market_structure(df, n)
    close = float(df["close"].iloc[-1]) if len(df) else float("nan")
    up = bool(structure == "bearish" and highs and close > highs[-1][1])
    down = bool(structure == "bullish" and lows and close < lows[-1][1])
    return {"structure": structure, "choch_up": up, "choch_down": down}


# ----------------------------------------------------------------------------------
# Order Block
# ----------------------------------------------------------------------------------


def find_order_block(
    df: pd.DataFrame,
    direction: str,
    atr: float,
    strength: float = 1.5,
    lookback: int = 60,
    search_back: int = 5,
) -> Optional[Dict]:
    """Eng yangi yaroqli Order Block (yoki None).

    BUY: kuchli ko'tarilgan sham (tana >= strength * ATR) dan oldingi oxirgi AYIQ sham.
    SELL: kuchli tushuvchi sham dan oldingi oxirgi KO'TARILGAN sham.
    Blok keyinroq yopilish bilan uzoq chegarasidan o'tilsa yaroqsiz. Qaytadi:
    {'low','high','idx','touches','mitigated'}.
    """
    if len(df) < 5 or not _valid_atr(atr):
        return None
    buy = str(direction).lower() == "buy"
    o = df["open"].to_numpy(dtype=float)
    h = df["high"].to_numpy(dtype=float)
    lw = df["low"].to_numpy(dtype=float)
    c = df["close"].to_numpy(dtype=float)
    n = len(df)
    for d in range(n - 1, max(0, n - lookback) - 1, -1):
        body = (c[d] - o[d]) if buy else (o[d] - c[d])
        if body < strength * float(atr):
            continue
        ob = None
        for k in range(d - 1, max(-1, d - 1 - search_back), -1):
            if (c[k] < o[k]) if buy else (c[k] > o[k]):
                ob = k
                break
        if ob is None:
            continue
        zone_low, zone_high = float(lw[ob]), float(h[ob])
        after_c, after_lw, after_h = c[d + 1 :], lw[d + 1 :], h[d + 1 :]
        if buy and (after_c < zone_low).any():
            continue
        if not buy and (after_c > zone_high).any():
            continue
        touches = (
            int((after_lw <= zone_high).sum())
            if buy
            else int((after_h >= zone_low).sum())
        )
        return {
            "low": zone_low,
            "high": zone_high,
            "idx": int(ob),
            "touches": touches,
            "mitigated": touches > 0,
        }
    return None


# ----------------------------------------------------------------------------------
# Pullback (BOS -> POI ga qaytish -> tasdiq) modeli
# ----------------------------------------------------------------------------------


def _buy_pullback(
    df: pd.DataFrame,
    atr: float,
    n: int,
    max_age: int,
    zone: Sequence[float],
    min_rr: float,
    require_pattern: bool,
    sl_buffer_atr: float,
    lookback: int,
    ob_strength: float,
    targets: Sequence[float],
) -> Optional[Dict]:
    size = len(df)
    if size < 2 * n + 5 or not _valid_atr(atr):
        return None
    hi = df["high"].to_numpy(dtype=float)
    lo = df["low"].to_numpy(dtype=float)
    cl = df["close"].to_numpy(dtype=float)

    start = max(0, size - lookback)
    h_pos = start + int(np.argmax(hi[start:]))
    age = size - 1 - h_pos
    if age < 1 or age > max_age:
        return None

    pivot_highs, pivot_lows = confirmed_pivots(df, n)
    legs = [(p, pr) for p, pr in pivot_lows if p < h_pos]
    if not legs:
        return None
    leg_pos, leg_start = legs[-1]
    priors = [pr for p, pr in pivot_highs if p < leg_pos]
    if not priors:
        return None
    leg_end = float(hi[h_pos])
    if leg_end <= priors[-1]:  # BOS yo'q: oldingi pivot high sinmagan
        return None
    leg = leg_end - leg_start
    if leg <= 0 or leg < float(atr):
        return None
    if lo[h_pos + 1 :].min() <= leg_start:  # leg boshi buzilgan
        return None

    entry = float(cl[-1])
    retrace = (leg_end - entry) / leg
    if not (float(zone[0]) <= retrace <= float(zone[1])):
        return None

    found = detect_patterns(df)
    patterns = list(found["bullish"])
    if require_pattern and not patterns:
        return None
    if not patterns and found["indecision"]:  # doji: bir necha sham kuting
        return None

    buffer = float(sl_buffer_atr) * float(atr)
    ob = find_order_block(df, "buy", atr, ob_strength, lookback)
    if ob is not None and ob["idx"] < leg_pos - 1:
        ob = None  # blok shu leg ga tegishli emas
    base = min(leg_start, ob["low"]) if ob else leg_start
    sl = float(base) - buffer
    risk = entry - sl
    if risk <= 0:
        return None
    tp1 = fib_price(leg_start, leg_end, targets[0])
    tp2 = fib_price(leg_start, leg_end, targets[1])
    tp3 = fib_price(leg_start, leg_end, targets[2])
    rr = (tp1 - entry) / risk
    if rr < float(min_rr):
        return None
    return {
        "name": "Pullback",
        "direction": "buy",
        "entry": entry,
        "sl": sl,
        "tp1": tp1,
        "tp2": tp2,
        "tp3": tp3,
        "rr": float(rr),
        "retrace": float(retrace),
        "leg_start": float(leg_start),
        "leg_end": leg_end,
        "patterns": patterns,
        "ob": ob,
    }


def pullback_setup(
    df: pd.DataFrame,
    atr: float,
    n: int = 5,
    max_age: int = 20,
    zone: Sequence[float] = (0.5, 0.786),
    min_rr: float = 1.5,
    require_pattern: bool = True,
    sl_buffer_atr: float = 0.1,
    lookback: int = 60,
    ob_strength: float = 1.5,
    targets: Sequence[float] = (1.272, 1.618, 2.0),
) -> Optional[Dict]:
    """BOS dan keyin POI ga qaytish (kitob kirish modeli). BUY yoki SELL setup, yo'q bo'lsa None.

    Maqsadlar leg (swing low -> BOS high) ning fibo kengayishlari: sukut 1.272 / 1.618 / 2.0
    (kitob: 1.272, 1.414, 1.618). ``min_rr`` TP1 ga nisbatan tekshiriladi.
    """
    args = (
        atr,
        n,
        max_age,
        zone,
        min_rr,
        require_pattern,
        sl_buffer_atr,
        lookback,
        ob_strength,
        tuple(targets),
    )
    buy = _buy_pullback(df, *args)
    if buy is not None:
        return buy
    return _unmirror(_buy_pullback(_negate(df), *args))


# ----------------------------------------------------------------------------------
# Fibo + Engulfing (kitob 3)
# ----------------------------------------------------------------------------------


def _sell_fibo_engulfing(
    df: pd.DataFrame,
    atr: float,
    lookback: int,
    max_age: int,
    zone: Sequence[float],
    min_rr: float,
    sl_buffer_atr: float,
    full: bool,
) -> Optional[Dict]:
    size = len(df)
    if size < 5 or not _valid_atr(atr):
        return None
    hi = df["high"].to_numpy(dtype=float)
    lo = df["low"].to_numpy(dtype=float)
    cl = df["close"].to_numpy(dtype=float)
    close = float(cl[-1])
    buffer = float(sl_buffer_atr) * float(atr)

    for k in range(0, max_age + 1):
        e = size - 1 - k
        if e < 1:
            break
        if not is_bearish_engulfing(df, idx=e, full=full):
            continue
        w0 = max(0, e - lookback + 1)
        sh_pos = w0 + int(np.argmax(hi[w0 : e + 1]))
        if e - sh_pos > 5:  # yutuvchi sham harakat tepasida bo'lishi kerak
            continue
        fibo0, fibo1 = float(hi[sh_pos]), float(lo[e])
        rng = fibo0 - fibo1
        if rng <= 0 or rng < float(atr):
            continue
        if k > 0:
            if hi[e + 1 :].max() > fibo0:  # SL darajasi allaqachon urilgan
                continue
            if lo[e + 1 :].min() < fibo1:  # harakat allaqachon fibo 1 dan o'tgan
                continue
        zone_low = fib_price(fibo0, fibo1, zone[1])  # 0.786 (pastroq narx)
        zone_high = fib_price(fibo0, fibo1, zone[0])  # 0.382 (yuqoriroq narx)
        if not (zone_low <= close <= zone_high):
            continue
        sl = fibo0 + buffer
        risk = sl - close
        if risk <= 0:
            continue
        tp1 = fib_price(fibo0, fibo1, 1.272)
        tp2 = fib_price(fibo0, fibo1, 1.618)
        tp3 = fib_price(
            fibo0, fibo1, 2.0
        )  # kitobda faqat TP1/TP2 bor; TP3 = 2.0 kengayish (qo'shimcha)
        rr = (close - tp1) / risk
        if rr < float(min_rr):
            continue
        return {
            "name": "Fibo+Engulfing",
            "direction": "sell",
            "entry": close,
            "sl": float(sl),
            "tp1": float(tp1),
            "tp2": float(tp2),
            "tp3": float(tp3),
            "rr": float(rr),
            "level": float((fibo0 - close) / rng),
            "fibo0": fibo0,
            "fibo1": fibo1,
            "engulf_age": int(k),
            "patterns": ["Bearish Engulfing"],
        }
    return None


def fibo_engulfing_setup(
    df: pd.DataFrame,
    atr: float,
    lookback: int = 30,
    max_age: int = 10,
    zone: Sequence[float] = (0.382, 0.786),
    min_rr: float = 1.5,
    sl_buffer_atr: float = 0.1,
    full: bool = True,
) -> Optional[Dict]:
    """Fibo+Engulfing setup (SELL: kitobdagidek; BUY: uning ko'zgudagi aksi) yoki None."""
    args = (atr, lookback, max_age, zone, min_rr, sl_buffer_atr, full)
    sell = _sell_fibo_engulfing(df, *args)
    if sell is not None:
        return sell
    mirrored = _sell_fibo_engulfing(_negate(df), *args)
    if mirrored is None:
        return None
    out = dict(mirrored)
    out["direction"] = "buy"
    for key in ("entry", "sl", "tp1", "tp2", "tp3", "fibo0", "fibo1"):
        out[key] = -float(out[key])
    out["patterns"] = ["Bullish Engulfing"]
    return out
