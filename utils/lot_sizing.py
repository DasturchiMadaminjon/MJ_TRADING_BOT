"""Risk asosida lot hisoblash va risk tekshiruvi (sof funksiyalar).

MetaTrader5 ga bog'liq emas, shuning uchun Windows'siz ham testlanadi.
Qoida: lot hech qachon rejalashtirilgan riskdan OSHMASLIGI kerak. Shu sababli
lot pastga yaxlitlanadi, minimal lotga ham yetmasa savdo ochilmaydi.
"""

from decimal import ROUND_DOWN, Decimal
from typing import Optional, Tuple


def floor_to_step(value: float, step: float) -> float:
    """value ni step ning karraligiga PASTGA yaxlitlaydi (hech qachon yuqoriga emas)."""
    if step <= 0:
        raise ValueError("step musbat bo'lishi kerak")
    # 8 xonaga yaxlitlash float shovqinini yo'qotadi: 0.0599999999 -> 0.06
    d_val = Decimal(str(round(float(value), 8)))
    d_step = Decimal(str(step))
    steps = (d_val / d_step).to_integral_value(rounding=ROUND_DOWN)
    return float(steps * d_step)


def risk_per_lot(sl_distance: float, tick_size: float, tick_value: float) -> float:
    """1.00 lot SL ga yetganda hisob valyutasidagi zarar."""
    return (sl_distance / tick_size) * tick_value


def lot_for_risk(
    equity: float,
    risk_pct: float,
    sl_distance: float,
    tick_size: float,
    tick_value: float,
    vol_min: float,
    vol_max: float,
    vol_step: float,
) -> Tuple[Optional[float], str]:
    """Kapitalning risk_pct foiziga mos lot. (lot, sabab) qaytaradi.

    lot None bo'lsa, savdo ochilmasligi kerak, sababi ikkinchi elementda.
    """
    if equity <= 0:
        return None, "Kapital 0 yoki manfiy."
    if risk_pct <= 0:
        return None, "Risk foizi musbat bo'lishi kerak."
    if sl_distance <= 0:
        return None, "SL masofasi noto'g'ri (SL belgilanmagan yoki kirishga teng)."
    if tick_size <= 0 or tick_value <= 0:
        return None, "Instrument tick ma'lumoti yo'q."

    budget = equity * risk_pct / 100.0
    per_lot = risk_per_lot(sl_distance, tick_size, tick_value)
    lot = floor_to_step(budget / per_lot, vol_step)

    if lot < vol_min:
        min_risk = vol_min * per_lot
        return None, (
            f"{risk_pct}% risk (${budget:.2f}) bilan minimal lot ({vol_min}) "
            f"ham sig'maydi: u ${min_risk:.2f} xavf tug'diradi."
        )
    return min(lot, vol_max), "OK"


def risk_check(
    volume: float,
    equity: float,
    sl_distance: float,
    tick_size: float,
    tick_value: float,
    max_risk_pct: float,
) -> Tuple[bool, float, float, str]:
    """Berilgan hajm shu hisob uchun ruxsat etilgan riskdan oshmasligini tekshiradi.

    Returns: (ruxsat, risk_usd, risk_foiz, sabab)
    """
    if sl_distance <= 0:
        return False, 0.0, 0.0, "SL belgilanmagan: risk hisoblab bo'lmaydi."
    if tick_size <= 0 or tick_value <= 0:
        return False, 0.0, 0.0, "Instrument tick ma'lumoti yo'q."
    if equity <= 0:
        return False, 0.0, 0.0, "Kapital 0 yoki manfiy."

    usd = volume * risk_per_lot(sl_distance, tick_size, tick_value)
    pct = usd / equity * 100.0
    if pct > max_risk_pct + 1e-9:
        return (
            False,
            usd,
            pct,
            f"{volume} lot SL da ${usd:.2f} ({pct:.1f}%) yo'qotadi, "
            f"limit {max_risk_pct}%.",
        )
    return True, usd, pct, "OK"
