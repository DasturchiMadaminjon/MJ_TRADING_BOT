"""Risk himoyasi: kunlik zarar byudjeti va umumiy ochiq risk (sof funksiyalar).

MetaTrader5 ga bog'liq emas, shuning uchun Windows'siz ham testlanadi.

Ikkita qo'shimcha to'siq (``utils.lot_sizing.risk_check`` ning yagona savdo
uchun tekshiruviga qo'shimcha):

* ``day_budget_check``: bugungi zarar + YANGI savdo SL ga yetsa, kunlik limitdan
  oshib ketmasligini oldindan tekshiradi. Limit allaqachon oshib ketgandan keyin
  to'xtatish (``check_daily_drawdown``) yetarli emas: bitta savdo uni oshirib
  yuborishi mumkin.
* ``total_risk_check``: hamma ochiq pozitsiyalar SL ga yetsa yo'qotiladigan
  jami summa (hisob kapitalining %) chegaradan oshmasligini tekshiradi.

Hamma limitda ``0`` = tekshiruv o'chiq.
"""

import math
from typing import Iterable, Mapping, Optional, Tuple


def parse_pct(raw, default: float) -> float:
    """Sozlama qiymatini foizga aylantiradi. Noto'g'ri/manfiy qiymat: default."""
    try:
        text = str(raw).strip().replace(",", ".")
        value = float(text)
    except (TypeError, ValueError):
        return float(default)
    if math.isnan(value) or math.isinf(value) or value < 0:
        return float(default)
    return value


def position_risk_usd(
    side: str,
    volume: float,
    entry: float,
    sl: float,
    tick_size: float,
    tick_value: float,
) -> Optional[float]:
    """Pozitsiya SL ga yetsa kirish narxiga nisbatan zarar ($).

    SL kirishdan foydali tomonda (breakeven yoki undan keyin) bo'lsa 0.0.
    SL yo'q yoki tick ma'lumoti yo'q bo'lsa None (noma'lum risk).
    """
    if not sl or sl <= 0 or tick_size <= 0 or tick_value <= 0:
        return None
    is_buy = str(side).upper() == "BUY"
    distance = (entry - sl) if is_buy else (sl - entry)
    if distance <= 0:
        return 0.0
    return float(volume) * (distance / tick_size) * tick_value


def open_risk_total(positions: Iterable[Mapping], unknown_usd: float) -> float:
    """Ochiq pozitsiyalarning jami riski ($). Noma'lum riskli pozitsiya
    ``unknown_usd`` deb hisoblanadi (odatda bitta savdo uchun ruxsat etilgan limit)."""
    total = 0.0
    for p in positions:
        usd = position_risk_usd(
            p["side"],
            p["volume"],
            p["entry"],
            p["sl"],
            p["tick_size"],
            p["tick_value"],
        )
        total += float(unknown_usd) if usd is None else usd
    return total


def total_risk_check(
    open_usd: float, new_usd: float, equity: float, max_pct: float
) -> Tuple[bool, float, str]:
    """(ruxsat, jami risk %, sabab). max_pct <= 0 bo'lsa tekshiruv o'chiq."""
    if max_pct <= 0:
        return True, 0.0, "OK"
    if equity <= 0:
        return False, 0.0, "Kapital 0 yoki manfiy."
    pct = (open_usd + new_usd) / equity * 100.0
    if pct > max_pct + 1e-9:
        return (
            False,
            pct,
            f"Umumiy ochiq risk {pct:.1f}% bo'lardi "
            f"(ochiq ${open_usd:.2f} + yangi ${new_usd:.2f}), limit {max_pct:.1f}%.",
        )
    return True, pct, "OK"


def day_budget_check(
    day_pnl_usd: float, base: float, limit_pct: float, new_risk_usd: float
) -> Tuple[bool, float, str]:
    """(ruxsat, qolgan byudjet $, sabab).

    Byudjet = baza * limit%. Bugungi zarar (realizatsiya + suzuvchi) undan ayriladi;
    foyda byudjetni limitdan oshirmaydi. limit_pct <= 0 bo'lsa tekshiruv o'chiq.
    """
    if limit_pct <= 0:
        return True, 0.0, "OK"
    if base <= 0:
        return False, 0.0, "Kunlik baza hisoblanmadi."
    budget = base * limit_pct / 100.0
    remaining = max(0.0, budget - max(0.0, -float(day_pnl_usd)))
    if new_risk_usd > remaining + 1e-9:
        return (
            False,
            remaining,
            f"Kunlik zarar byudjeti yetmaydi: yangi savdo SL da ${new_risk_usd:.2f} "
            f"yo'qotadi, bugun qolgan byudjet ${remaining:.2f} "
            f"(limit {limit_pct:g}%).",
        )
    return True, remaining, "OK"


def weekly_loss_check(
    week_pnl_usd: float,
    week_base: float,
    limit_pct: float,
    new_risk_usd: float = 0.0,
) -> Tuple[bool, float, str]:
    """Haftalik zarar limiti (dushanbadan boshlab). (ruxsat, qolgan_byudjet_$, sabab).

    limit_pct <= 0 bo'lsa tekshiruv o'chiq.
    """
    if limit_pct <= 0:
        return True, 0.0, "OK"
    if week_base <= 0:
        return False, 0.0, "Haftalik baza hisoblanmadi."
    budget = float(week_base) * float(limit_pct) / 100.0
    loss_so_far = max(0.0, -float(week_pnl_usd))
    remaining = max(0.0, budget - loss_so_far)
    if loss_so_far >= budget - 1e-9 or float(new_risk_usd) > remaining + 1e-9:
        return (
            False,
            remaining,
            f"Haftalik zarar limiti ({limit_pct:g}%) ga yetildi/oshadi: "
            f"hafta zarari ${loss_so_far:.2f}, qolgan byudjet ${remaining:.2f}.",
        )
    return True, remaining, "OK"


def total_drawdown_check(
    peak_equity: float,
    current_equity: float,
    limit_pct: float,
) -> Tuple[bool, float, str]:
    """Pik kapitalga nisbatan umumiy drawdown kill-switch. (ruxsat, dd_pct, sabab).

    limit_pct <= 0 bo'lsa tekshiruv o'chiq.
    """
    if limit_pct <= 0 or peak_equity <= 0:
        return True, 0.0, "OK"
    dd_pct = max(0.0, (float(peak_equity) - float(current_equity)) / float(peak_equity) * 100.0)
    if dd_pct >= float(limit_pct) - 1e-9:
        return (
            False,
            round(dd_pct, 2),
            f"Umumiy Drawdown Kill-Switch ({limit_pct:g}%): pik ${peak_equity:.2f} -> "
            f"joriy ${current_equity:.2f} (-{dd_pct:.2f}%).",
        )
    return True, round(dd_pct, 2), "OK"
