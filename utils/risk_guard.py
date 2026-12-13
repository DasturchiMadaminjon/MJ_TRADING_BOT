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

* ``weekly_loss_check``: dushanbadan (00:00 UTC) beri yopiq + ochiq zarar haftalik
  limitdan oshmasligini tekshiradi.
* ``total_drawdown_check``: hisob equity si pik (eng yuqori) equity dan necha % tushganini
  hisoblaydi va umumiy drawdown limitiga yetganda kill-switch signalini beradi.

Hamma limitda ``0`` = tekshiruv o'chiq.
"""

import math
from datetime import datetime, timedelta, timezone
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


def week_budget_check(
    week_pnl_usd: float, base: float, limit_pct: float, new_risk_usd: float
) -> Tuple[bool, float, str]:
    """(ruxsat, qolgan byudjet $, sabab): haftalik zarar byudjeti, savdo OLDIDAN.

    ``day_budget_check`` ning haftalik ko'zgusi (v27.5 ``weekly_loss_check(..., new_risk)``
    g'oyasi): byudjet = baza * limit%; shu haftaning zarari (realizatsiya + suzuvchi)
    undan ayriladi, foyda byudjetni oshirmaydi. Yangi savdo SL ga yetsa limitdan
    oshadigan bo'lsa, savdo ochilmaydi (limitga yetgandan KEYIN emas, OLDIN to'xtaydi).
    limit_pct <= 0: tekshiruv o'chiq. Noto'g'ri son (NaN, baza <= 0): xavfsiz tomon - rad.
    """
    limit = _finite(limit_pct)
    if limit is not None and limit <= 0:
        return True, 0.0, "OK"
    pnl, basis, risk = _finite(week_pnl_usd), _finite(base), _finite(new_risk_usd)
    if limit is None or pnl is None or risk is None:
        return False, 0.0, "Haftalik byudjet hisoblanmadi: noto'g'ri son."
    if basis is None or basis <= 0:
        return False, 0.0, "Haftalik baza hisoblanmadi."
    budget = basis * limit / 100.0
    remaining = max(0.0, budget - max(0.0, -pnl))
    if risk > remaining + 1e-9:
        return (
            False,
            remaining,
            f"Haftalik zarar byudjeti yetmaydi: yangi savdo SL da ${risk:.2f} "
            f"yo'qotadi, shu hafta qolgan byudjet ${remaining:.2f} "
            f"(limit {limit:g}%).",
        )
    return True, remaining, "OK"


def week_start_utc(now: datetime) -> datetime:
    """Joriy haftaning boshi: dushanba 00:00 UTC. Naive vaqt UTC deb olinadi."""
    moment = (
        now.replace(tzinfo=timezone.utc)
        if now.tzinfo is None
        else now.astimezone(timezone.utc)
    )
    midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight - timedelta(days=midnight.weekday())


def _finite(value) -> Optional[float]:
    """Chekli son yoki None (NaN, inf, matn, None)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def weekly_loss_status(
    closed_pnl_usd: float, floating_pnl_usd: float, base_usd: float, limit_pct: float
) -> Tuple[bool, float, str]:
    """(ruxsat, haftalik zarar %, sabab): MT5Client ning haftalik kill-switch tekshiruvi.

    Zarar = -(dushanbadan beri yopiq P&L + hozirgi ochiq (suzuvchi) P&L), bazaga nisbatan.
    Baza = hafta boshidagi balans. Foyda zarar hisoblanmaydi (0%). Zarar limitga YETGANDA
    (>=) savdo bloklanadi, kunlik himoya bilan bir xil. limit_pct <= 0: tekshiruv o'chiq.
    Noto'g'ri raqam yoki baza yo'q bo'lsa xavfsiz tomonga: bloklanadi.
    """
    limit = _finite(limit_pct)
    if limit is None or limit <= 0:
        return True, 0.0, "OK"
    closed, floating, base = _finite(closed_pnl_usd), _finite(floating_pnl_usd), _finite(base_usd)
    if closed is None or floating is None:
        return False, 0.0, "Haftalik natija hisoblanmadi (qiymat noto'g'ri). Savdo bloklandi."
    if base is None or base <= 0:
        return False, 0.0, "Haftalik baza hisoblanmadi."
    total = closed + floating
    pct = max(0.0, -total / base * 100.0)
    if pct >= limit - 1e-9:
        return (
            False,
            pct,
            f"Haftalik zarar limiti ({limit:g}%) ga yetildi: <b>-{pct:.1f}%</b> "
            f"(dushanbadan beri ${total:+.2f}). Yangi savdo bloklandi.",
        )
    return True, pct, "OK"


def total_drawdown_status(
    equity: float, peak_equity, limit_pct: float
) -> Tuple[bool, float, float, str]:
    """(ruxsat, drawdown %, yangi pik equity, sabab): MT5Client ning umumiy DD tekshiruvi.

    Pik equity FAQAT oshganda yangilanadi (``max(eski pik, equity)``): chaqiruvchi
    qaytgan pikni saqlaydi. Pik noma'lum (0, None, matn) bo'lsa, joriy equity pik
    bo'ladi. Drawdown limitga YETGANDA (>=) ruxsat berilmaydi (kill-switch).
    limit_pct <= 0: hech qachon bloklamaydi, lekin pik hisoblanaveradi.
    Equity 0, manfiy yoki noto'g'ri bo'lsa xavfsiz tomonga: bloklanadi.
    """
    eq = _finite(equity)
    known_peak = _finite(peak_equity)
    known_peak = known_peak if known_peak is not None and known_peak > 0 else 0.0
    if eq is None or eq <= 0:
        return (
            False,
            0.0,
            known_peak,
            "Kapital 0, manfiy yoki noma'lum: umumiy drawdown hisoblanmadi. Savdo bloklandi.",
        )
    new_peak = max(known_peak, eq)
    dd_pct = (new_peak - eq) / new_peak * 100.0
    limit = _finite(limit_pct)
    if limit is None or limit <= 0:
        return True, dd_pct, new_peak, "OK"
    if dd_pct >= limit - 1e-9:
        return (
            False,
            dd_pct,
            new_peak,
            f"Umumiy drawdown kill-switch: equity ${eq:.2f}, pik ${new_peak:.2f} dan "
            f"<b>-{dd_pct:.1f}%</b> tushdi (limit {limit:g}%). Savdo to'xtatildi.",
        )
    return True, dd_pct, new_peak, "OK"


def weekly_loss_check(
    week_pnl_usd: float,
    week_base: float,
    limit_pct: float,
    new_risk_usd: float = 0.0,
) -> Tuple[bool, float, str]:
    """(ruxsat, qolgan byudjet $, sabab): haftalik zarar limiti (v27.6 shartnomasi).

    Byudjet = baza * limit%. Shu haftaning zarari (``week_pnl_usd`` < 0) undan ayriladi,
    foyda byudjetni oshirmaydi. Zarar byudjetga yetgan bo'lsa yoki ``new_risk_usd``
    qolgan byudjetdan oshsa False. ``limit_pct`` <= 0: tekshiruv o'chiq. Noto'g'ri
    son (NaN, matn) yoki baza <= 0: xavfsiz tomonga, rad. Hisob bo'yicha kill-switch
    (yopiq + suzuvchi P&L, ogohlantirish) uchun ``weekly_loss_status``.
    """
    limit = _finite(limit_pct)
    if limit is not None and limit <= 0:
        return True, 0.0, "OK"
    pnl, base, risk = _finite(week_pnl_usd), _finite(week_base), _finite(new_risk_usd)
    if limit is None or pnl is None or risk is None:
        return False, 0.0, "Haftalik natija hisoblanmadi: noto'g'ri son."
    if base is None or base <= 0:
        return False, 0.0, "Haftalik baza hisoblanmadi."
    budget = base * limit / 100.0
    loss_so_far = max(0.0, -pnl)
    remaining = max(0.0, budget - loss_so_far)
    if loss_so_far >= budget - 1e-9 or risk > remaining + 1e-9:
        return (
            False,
            remaining,
            f"Haftalik zarar limiti ({limit:g}%) ga yetildi/oshadi: "
            f"hafta zarari ${loss_so_far:.2f}, qolgan byudjet ${remaining:.2f}.",
        )
    return True, remaining, "OK"


def total_drawdown_check(
    peak_equity: float, current_equity: float, limit_pct: float
) -> Tuple[bool, float, str]:
    """(ruxsat, drawdown %, sabab): pik kapitalga nisbatan umumiy drawdown (v27.6).

    ``limit_pct`` <= 0 yoki pik noma'lum (<= 0): tekshiruv o'chiq (ruxsat). Noto'g'ri
    son (NaN, matn, None) rad etiladi. Pikni saqlaydigan, hisob bo'yicha kill-switch
    (latch) uchun ``total_drawdown_status``.
    """
    limit = _finite(limit_pct)
    if limit is not None and limit <= 0:
        return True, 0.0, "OK"
    peak, equity = _finite(peak_equity), _finite(current_equity)
    if limit is None or peak is None or equity is None:
        return False, 0.0, "Umumiy drawdown hisoblanmadi: noto'g'ri son."
    if peak <= 0:
        return True, 0.0, "OK"
    dd_pct = max(0.0, (peak - equity) / peak * 100.0)
    if dd_pct >= limit - 1e-9:
        return (
            False,
            round(dd_pct, 2),
            f"Umumiy Drawdown Kill-Switch ({limit:g}%): pik ${peak:.2f} -> "
            f"joriy ${equity:.2f} (-{dd_pct:.2f}%).",
        )
    return True, round(dd_pct, 2), "OK"
