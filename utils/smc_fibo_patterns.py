"""Fibonachchi + Engulfing, Order Block va CHoCH yordamchi funksiyalari.

Manba:
- 01_SMC_darslik_Marcos_Leitao.txt (1, 4, 9, 11-boblar)
- 03_Fibo_Engulfing_strategiyasi.txt (Engulfing + 0.382-0.786 + 1.272/1.618)
"""

from typing import Dict, Optional, Tuple
import pandas as pd


def detect_engulfing(df: pd.DataFrame) -> Dict[str, bool]:
    """Bullish va Bearish Engulfing shamlarini aniqlash."""
    res = {"bullish_engulfing": False, "bearish_engulfing": False}
    if df is None or len(df) < 2:
        return res

    prev = df.iloc[-2]
    curr = df.iloc[-1]

    prev_body_top = max(float(prev["open"]), float(prev["close"]))
    prev_body_bot = min(float(prev["open"]), float(prev["close"]))

    # Bullish Engulfing: oldingi qizil shamni hozirgi yashil sham to'liq yutadi
    if float(prev["close"]) < float(prev["open"]) and float(curr["close"]) > float(curr["open"]):
        if float(curr["close"]) >= prev_body_top and float(curr["open"]) <= prev_body_bot:
            res["bullish_engulfing"] = True

    # Bearish Engulfing: oldingi yashil shamni hozirgi qizil sham to'liq yutadi
    if float(prev["close"]) > float(prev["open"]) and float(curr["close"]) < float(curr["open"]):
        if float(curr["open"]) >= prev_body_top and float(curr["close"]) <= prev_body_bot:
            res["bearish_engulfing"] = True

    return res


def detect_order_blocks(df: pd.DataFrame, lookback: int = 30) -> Dict[str, Optional[Tuple[float, float]]]:
    """Impulsdan oldingi oxirgi qarama-qarshi shamni (Order Block) topish."""
    res: Dict[str, Optional[Tuple[float, float]]] = {"bullish": None, "bearish": None}
    if df is None or len(df) < 5:
        return res

    sub = df.tail(lookback)
    for i in range(len(sub) - 2, 0, -1):
        c = sub.iloc[i]
        nxt = sub.iloc[i + 1]
        body_c = abs(float(c["close"]) - float(c["open"]))
        body_nxt = abs(float(nxt["close"]) - float(nxt["open"]))
        if body_c <= 0:
            continue

        # Bullish OB: qizil shamdan keyin kuchli yashil impuls
        if (
            res["bullish"] is None
            and float(c["close"]) < float(c["open"])
            and float(nxt["close"]) > float(nxt["open"])
            and body_nxt > body_c * 1.3
        ):
            res["bullish"] = (float(c["low"]), float(c["high"]))

        # Bearish OB: yashil shamdan keyin kuchli qizil impuls
        if (
            res["bearish"] is None
            and float(c["close"]) > float(c["open"])
            and float(nxt["close"]) < float(nxt["open"])
            and body_nxt > body_c * 1.3
        ):
            res["bearish"] = (float(c["low"]), float(c["high"]))

        if res["bullish"] and res["bearish"]:
            break

    return res


def calc_fibo_engulfing_levels(
    direction: str, swing_low: float, swing_high: float
) -> Dict[str, float]:
    """03_Fibo_Engulfing_strategiyasi.txt bo'yicha 0.382-0.786 zona va 1.272 / 1.618 TP."""
    rng = float(swing_high) - float(swing_low)
    if rng <= 0:
        return {}

    if direction.lower() == "sell":
        # Fibo 0 = swing_high (SL), Fibo 1 = swing_low
        return {
            "sl": swing_high,
            "entry_min": swing_low + 0.214 * rng,  # 0.786 daraja
            "entry_max": swing_low + 0.618 * rng,  # 0.382 daraja
            "tp1_1272": swing_low - 0.272 * rng,
            "tp2_1618": swing_low - 0.618 * rng,
        }
    else:
        # Fibo 0 = swing_low (SL), Fibo 1 = swing_high
        return {
            "sl": swing_low,
            "entry_min": swing_high - 0.618 * rng,  # 0.382 daraja
            "entry_max": swing_high - 0.214 * rng,  # 0.786 daraja
            "tp1_1272": swing_high + 0.272 * rng,
            "tp2_1618": swing_high + 0.618 * rng,
        }
