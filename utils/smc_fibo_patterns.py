"""Fibonachchi + Engulfing va Order Block funksiyalari (v27.5 dan ko'chirilgan).

Manba:
- 01_SMC_darslik_Marcos_Leitao.txt (1, 4, 9, 11-boblar)
- 03_Fibo_Engulfing_strategiyasi.txt (Engulfing + 0.382-0.786 + 1.272/1.618)

Barcha funksiyalar sof (bazaga/tarmoqqa bog'liq emas). Algoritmlar v27.5 bilan bir xil;
farq: noto'g'ri kirish (NaN, bo'sh, noma'lum ustun) istisno ko'tarmaydi.
"""

import math
from typing import Dict, Optional, Tuple

import pandas as pd

__all__ = [
    "detect_engulfing",
    "detect_order_blocks",
    "calc_fibo_engulfing_levels",
]

OB_IMPULSE_RATIO = 1.3  # impuls tanasi OB tanasidan kamida 1.3 baravar katta


def _body(candle) -> Tuple[float, float]:
    return float(candle["open"]), float(candle["close"])


def detect_engulfing(df: Optional[pd.DataFrame]) -> Dict[str, bool]:
    """Bullish va Bearish Engulfing shamlarini aniqlaydi (oxirgi ikki sham)."""
    res = {"bullish_engulfing": False, "bearish_engulfing": False}
    if df is None or len(df) < 2:
        return res
    try:
        prev_open, prev_close = _body(df.iloc[-2])
        curr_open, curr_close = _body(df.iloc[-1])
    except (KeyError, TypeError, ValueError):
        return res

    body_top = max(prev_open, prev_close)
    body_bot = min(prev_open, prev_close)

    # Bullish: oldingi qizil shamni hozirgi yashil sham to'liq yutadi
    if prev_close < prev_open and curr_close > curr_open:
        if curr_close >= body_top and curr_open <= body_bot:
            res["bullish_engulfing"] = True

    # Bearish: oldingi yashil shamni hozirgi qizil sham to'liq yutadi
    if prev_close > prev_open and curr_close < curr_open:
        if curr_open >= body_top and curr_close <= body_bot:
            res["bearish_engulfing"] = True
    return res


def detect_order_blocks(
    df: Optional[pd.DataFrame], lookback: int = 30
) -> Dict[str, Optional[Tuple[float, float]]]:
    """Impulsdan oldingi oxirgi qarama-qarshi shamni (Order Block) topadi.

    Qaytaradi: {"bullish": (low, high) | None, "bearish": (low, high) | None}.
    """
    res: Dict[str, Optional[Tuple[float, float]]] = {"bullish": None, "bearish": None}
    if df is None or len(df) < 5:
        return res
    try:
        sub = df.tail(lookback)
        for i in range(len(sub) - 2, 0, -1):
            c_open, c_close = _body(sub.iloc[i])
            n_open, n_close = _body(sub.iloc[i + 1])
            body_c = abs(c_close - c_open)
            body_n = abs(n_close - n_open)
            if body_c <= 0:
                continue
            strong = body_n > body_c * OB_IMPULSE_RATIO
            zone = (float(sub.iloc[i]["low"]), float(sub.iloc[i]["high"]))

            # Bullish OB: qizil shamdan keyin kuchli yashil impuls
            if (
                res["bullish"] is None
                and c_close < c_open
                and n_close > n_open
                and strong
            ):
                res["bullish"] = zone
            # Bearish OB: yashil shamdan keyin kuchli qizil impuls
            if (
                res["bearish"] is None
                and c_close > c_open
                and n_close < n_open
                and strong
            ):
                res["bearish"] = zone
            if res["bullish"] and res["bearish"]:
                break
    except (KeyError, TypeError, ValueError):
        return {"bullish": None, "bearish": None}
    return res


def calc_fibo_engulfing_levels(
    direction: str, swing_low: float, swing_high: float
) -> Dict[str, float]:
    """0.382-0.786 kirish zonasi va 1.272 / 1.618 maqsadlari (03_Fibo_Engulfing).

    SELL: Fibo 0 = swing_high (SL), 1 = swing_low; BUY: aksincha.
    Diapazon noto'g'ri bo'lsa (high <= low yoki son emas) bo'sh lug'at qaytadi.
    """
    try:
        low, high = float(swing_low), float(swing_high)
    except (TypeError, ValueError):
        return {}
    if not (math.isfinite(low) and math.isfinite(high)):
        return {}
    rng = high - low
    if rng <= 0:
        return {}

    if str(direction).lower() == "sell":
        return {
            "sl": high,
            "entry_min": low + 0.214 * rng,  # 0.786 daraja
            "entry_max": low + 0.618 * rng,  # 0.382 daraja
            "tp1_1272": low - 0.272 * rng,
            "tp2_1618": low - 0.618 * rng,
        }
    return {
        "sl": low,
        "entry_min": high - 0.618 * rng,  # 0.382 daraja
        "entry_max": high - 0.214 * rng,  # 0.786 daraja
        "tp1_1272": high + 0.272 * rng,
        "tp2_1618": high + 0.618 * rng,
    }
