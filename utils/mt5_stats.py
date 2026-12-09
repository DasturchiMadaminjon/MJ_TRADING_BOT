"""MT5 deal tarixidan statistika (sof funksiyalar, MetaTrader5 ga bog'liq emas).

Asosiy qoida: depozit va yechib olish (DEAL_TYPE_BALANCE) hech qachon foyda yoki
zarar hisoblanmaydi. Broker ularni qaysi `entry` bilan belgilashidan qat'i nazar,
faqat deal TURI (BUY/SELL) bo'yicha ajratiladi.
"""

from collections import namedtuple
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

DEAL_TYPE_BUY = 0
DEAL_TYPE_SELL = 1
DEAL_TYPE_BALANCE = 2

DEAL_ENTRY_IN = 0
CLOSING_ENTRIES = (1, 2, 3)  # OUT, INOUT, OUT_BY

BREAKEVEN_EPS = 0.005  # $0.005 dan kichik natija: nol (na yutuq, na zarar)

ClosedTrade = namedtuple("ClosedTrade", "position_id pnl close_time")
Event = namedtuple("Event", "time kind amount")  # kind: "trade" | "transfer"


def _is_trade_deal(d) -> bool:
    return int(getattr(d, "type", -1)) in (DEAL_TYPE_BUY, DEAL_TYPE_SELL)


def _is_transfer(d) -> bool:
    return int(getattr(d, "type", -1)) == DEAL_TYPE_BALANCE


def deal_pnl(d) -> float:
    """Bitta savdo dealining sof natijasi (profit + swap + komissiya + fee)."""
    return sum(
        float(getattr(d, attr, 0.0) or 0.0)
        for attr in ("profit", "swap", "commission", "fee")
    )


def realized_pnl(deals: Iterable, since: Optional[float] = None) -> float:
    """Realizatsiya qilingan sof P&L (pul bo'yicha). Depozit/yechish kirmaydi."""
    total = 0.0
    for d in deals:
        if not _is_trade_deal(d):
            continue
        if since is not None and float(getattr(d, "time", 0)) < since:
            continue
        total += deal_pnl(d)
    return total


def balance_transfers(deals: Iterable) -> List[Event]:
    """Depozit (+) va yechib olish (-) hodisalari."""
    return [
        Event(int(getattr(d, "time", 0)), "transfer", float(d.profit))
        for d in deals
        if _is_transfer(d)
    ]


def balance_events(deals: Iterable) -> List[Event]:
    """Balansni o'zgartirgan barcha hodisalar, vaqt bo'yicha tartiblangan."""
    events: List[Event] = []
    for d in deals:
        t = int(getattr(d, "time", 0))
        if _is_trade_deal(d):
            amount = deal_pnl(d)
            if amount != 0.0:
                events.append(Event(t, "trade", amount))
        elif _is_transfer(d):
            events.append(Event(t, "transfer", float(d.profit)))
    events.sort(key=lambda e: e.time)
    return events


def closed_trades(
    deals: Iterable, open_position_ids: Iterable[int] = ()
) -> List[ClosedTrade]:
    """Deallarni pozitsiya bo'yicha guruhlab, to'liq yopilgan bitimlarni beradi.

    Qisman yopish (TP1 da 50%) bitta bitim hisoblanadi. Hali ochiq pozitsiya
    (runner) to'liq yopilgunga qadar bitim emas.
    """
    open_ids = {int(x) for x in open_position_ids}
    groups: Dict[int, List] = {}
    for d in deals:
        if not _is_trade_deal(d):
            continue
        pid = int(getattr(d, "position_id", 0) or 0)
        if pid == 0:
            continue
        pnl, closed, last = groups.setdefault(pid, [0.0, False, 0])
        groups[pid] = [
            pnl + deal_pnl(d),
            closed or int(getattr(d, "entry", -1)) in CLOSING_ENTRIES,
            max(last, int(getattr(d, "time", 0))),
        ]
    trades = [
        ClosedTrade(pid, pnl, last)
        for pid, (pnl, closed, last) in groups.items()
        if closed and pid not in open_ids
    ]
    trades.sort(key=lambda t: t.close_time)
    return trades


def compute_stats(trades: Sequence[ClosedTrade]) -> Dict:
    """Win-Rate, Profit Factor, o'rtacha yutuq/zarar, seriyalar."""
    pnls = [t.pnl for t in trades]
    wins = [p for p in pnls if p > BREAKEVEN_EPS]
    losses = [p for p in pnls if p < -BREAKEVEN_EPS]
    n = len(pnls)
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    if gross_loss > 0:
        profit_factor = gross_profit / gross_loss
    else:
        profit_factor = 99.99 if gross_profit > 0 else 0.0
    avg_win = gross_profit / len(wins) if wins else 0.0
    avg_loss = gross_loss / len(losses) if losses else 0.0

    max_win_streak = max_loss_streak = cur_w = cur_l = 0
    for p in pnls:
        if p > BREAKEVEN_EPS:
            cur_w, cur_l = cur_w + 1, 0
            max_win_streak = max(max_win_streak, cur_w)
        elif p < -BREAKEVEN_EPS:
            cur_l, cur_w = cur_l + 1, 0
            max_loss_streak = max(max_loss_streak, cur_l)

    return {
        "trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "breakeven": n - len(wins) - len(losses),
        "win_rate": (len(wins) / n * 100.0) if n else 0.0,
        "net_profit": sum(pnls),
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "profit_factor": profit_factor,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "rr_ratio": (avg_win / avg_loss) if avg_loss > 0 else 0.0,
        "best_trade": max(pnls) if pnls else 0.0,
        "worst_trade": min(pnls) if pnls else 0.0,
        "max_win_streak": max_win_streak,
        "max_loss_streak": max_loss_streak,
    }


def window_start_balance(balance_now: float, events: Iterable[Event]) -> float:
    """Davr boshidagi balans: hozirgi balans - davr ichidagi barcha o'zgarishlar."""
    return balance_now - sum(e.amount for e in events)


def max_drawdown(
    events: Sequence[Event],
    start_balance: float,
    final_equity: Optional[float] = None,
) -> Tuple[float, float]:
    """Balans egri chizig'idagi maksimal pasayish: (USD, cho'qqiga nisbatan %).

    Depozit/yechish cho'qqini ham, balansni ham bir xil surib qo'yadi, shuning
    uchun ular na pasayish, na tiklanish bo'lib ko'rinadi. final_equity berilsa,
    hozirgi suzuvchi zarar ham hisobga olinadi.
    """
    balance = peak = float(start_balance)
    dd_usd = dd_pct = 0.0

    def note(level: float) -> None:
        nonlocal dd_usd, dd_pct
        drop = peak - level
        if drop > dd_usd:
            dd_usd = drop
        if peak > 0 and drop / peak * 100.0 > dd_pct:
            dd_pct = drop / peak * 100.0

    for e in sorted(events, key=lambda x: x.time):
        if e.kind == "transfer":
            balance += e.amount
            peak += e.amount
        else:
            balance += e.amount
            peak = max(peak, balance)
            note(balance)
    if final_equity is not None:
        note(float(final_equity))
    return dd_usd, dd_pct


def daily_pnl_pct(
    balance: float, realized_today: float, floating: float
) -> Tuple[float, float, float]:
    """Kunlik natija: (jami $, baza $, imzoli %).

    Baza = kun boshidagi balans (+ bugungi depozit). Hozirgi balans emas,
    chunki bugungi zarar bazani kichraytirib, foizni sun'iy oshirib yuboradi.
    """
    total = realized_today + floating
    base = max(balance - realized_today, 1.0)
    return total, base, total / base * 100.0
