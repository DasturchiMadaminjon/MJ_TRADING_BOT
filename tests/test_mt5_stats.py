"""utils/mt5_stats.py uchun testlar.

Asosiy maqsad: depozit/yechib olish (BALANCE dealari) hech qachon foyda,
zarar, Win-Rate, Profit Factor yoki Max DD ga aralashmasligi kerak.
"""

from types import SimpleNamespace as NS

import pytest

from utils import mt5_stats as ms

BUY, SELL, BALANCE = 0, 1, 2
IN, OUT, INOUT, OUT_BY = 0, 1, 2, 3


def deal(
    type_=SELL,
    entry=OUT,
    profit=0.0,
    pid=1,
    time=1000,
    commission=0.0,
    swap=0.0,
    fee=0.0,
):
    return NS(
        type=type_,
        entry=entry,
        profit=profit,
        position_id=pid,
        time=time,
        commission=commission,
        swap=swap,
        fee=fee,
    )


def trade(pnl, pid=1, t=1000):
    return ms.ClosedTrade(position_id=pid, pnl=pnl, close_time=t)


# ── realized_pnl ──────────────────────────────────────────────────────────────
def test_realized_pnl_excludes_deposit_even_if_broker_marks_it_out():
    deals = [
        deal(BALANCE, OUT, profit=70.0, pid=0),
        deal(SELL, OUT, profit=-2.0, pid=5),
    ]
    assert ms.realized_pnl(deals) == pytest.approx(-2.0)


def test_realized_pnl_excludes_deposit_marked_in():
    deals = [deal(BALANCE, IN, profit=70.0, pid=0), deal(SELL, OUT, profit=1.5)]
    assert ms.realized_pnl(deals) == pytest.approx(1.5)


def test_realized_pnl_counts_entry_commission_swap_and_fee():
    deals = [
        deal(BUY, IN, profit=0.0, commission=-0.5, pid=5, time=10),
        deal(SELL, OUT, profit=3.0, commission=-0.5, swap=-0.2, fee=-0.1, time=20),
    ]
    assert ms.realized_pnl(deals) == pytest.approx(1.7)


def test_realized_pnl_since_filters_by_time():
    deals = [deal(profit=5.0, time=100), deal(profit=-2.0, time=200)]
    assert ms.realized_pnl(deals, since=150) == pytest.approx(-2.0)


# ── balance_transfers / balance_events ───────────────────────────────────────
def test_transfers_contain_only_balance_deals():
    deals = [
        deal(BALANCE, IN, profit=70.0, pid=0, time=5),
        deal(SELL, OUT, profit=-2.0, time=6),
        deal(BALANCE, OUT, profit=-10.0, pid=0, time=7),
    ]
    assert [t.amount for t in ms.balance_transfers(deals)] == [70.0, -10.0]


def test_balance_events_sorted_by_time_and_typed():
    deals = [
        deal(SELL, OUT, profit=-2.0, time=20),
        deal(BALANCE, IN, profit=70.0, pid=0, time=10),
    ]
    events = ms.balance_events(deals)
    assert [(e.kind, e.amount) for e in events] == [
        ("transfer", 70.0),
        ("trade", -2.0),
    ]


# ── closed_trades ────────────────────────────────────────────────────────────
def test_partial_close_is_one_trade():
    deals = [
        deal(BUY, IN, pid=7, time=10),
        deal(SELL, OUT, profit=3.0, pid=7, time=20),
        deal(SELL, OUT, profit=0.0, pid=7, time=30),
    ]
    trades = ms.closed_trades(deals)
    assert len(trades) == 1
    assert trades[0].pnl == pytest.approx(3.0)
    assert trades[0].close_time == 30


def test_still_open_position_is_not_a_closed_trade():
    deals = [
        deal(BUY, IN, pid=8, time=10),
        deal(SELL, OUT, profit=3.0, pid=8, time=20),
    ]
    assert ms.closed_trades(deals, open_position_ids={8}) == []


def test_balance_deals_and_entry_only_positions_are_not_trades():
    deals = [
        deal(BALANCE, OUT, profit=70.0, pid=0),
        deal(BUY, IN, pid=9, time=10),
    ]
    assert ms.closed_trades(deals) == []


def test_out_by_entry_closes_trade():
    deals = [
        deal(BUY, IN, pid=3, time=1),
        deal(SELL, OUT_BY, profit=-1.0, pid=3, time=2),
    ]
    assert len(ms.closed_trades(deals)) == 1


# ── compute_stats ────────────────────────────────────────────────────────────
def test_stats_win_rate_profit_factor_and_averages():
    st = ms.compute_stats([trade(10), trade(-5), trade(5), trade(-5)])
    assert st["trades"] == 4
    assert st["wins"] == 2 and st["losses"] == 2
    assert st["win_rate"] == pytest.approx(50.0)
    assert st["gross_profit"] == pytest.approx(15.0)
    assert st["gross_loss"] == pytest.approx(10.0)
    assert st["profit_factor"] == pytest.approx(1.5)
    assert st["net_profit"] == pytest.approx(5.0)
    assert st["avg_win"] == pytest.approx(7.5)
    assert st["avg_loss"] == pytest.approx(5.0)
    assert st["rr_ratio"] == pytest.approx(1.5)
    assert st["best_trade"] == 10 and st["worst_trade"] == -5


def test_stats_without_trades_are_zero():
    st = ms.compute_stats([])
    assert st["trades"] == 0 and st["win_rate"] == 0.0
    assert st["profit_factor"] == 0.0 and st["net_profit"] == 0.0


def test_stats_only_wins_profit_factor_capped():
    assert ms.compute_stats([trade(1), trade(2)])["profit_factor"] == 99.99


def test_breakeven_is_neither_win_nor_loss_but_counts_as_trade():
    st = ms.compute_stats([trade(5), trade(0.0), trade(-5)])
    assert st["trades"] == 3
    assert st["wins"] == 1 and st["losses"] == 1 and st["breakeven"] == 1
    assert st["win_rate"] == pytest.approx(33.3, abs=0.05)


def test_streaks():
    pnls = [1, 1, -1, -1, -1, 1]
    st = ms.compute_stats([trade(p) for p in pnls])
    assert st["max_win_streak"] == 2
    assert st["max_loss_streak"] == 3


# ── max_drawdown ─────────────────────────────────────────────────────────────
def ev(kind, amount, t):
    return ms.Event(time=t, kind=kind, amount=amount)


def test_max_dd_percent_uses_peak_balance_not_current_balance():
    # 70$ dan boshlab 7$ yo'qotildi: 7/70 = 10% (7/63 = 11.1% emas)
    usd, pct = ms.max_drawdown([ev("trade", -7.0, 1)], start_balance=70.0)
    assert usd == pytest.approx(7.0)
    assert pct == pytest.approx(10.0)


def test_deposit_is_not_drawdown_and_not_profit():
    events = [ev("transfer", 70.0, 1), ev("trade", -7.0, 2)]
    usd, pct = ms.max_drawdown(events, start_balance=0.0)
    assert usd == pytest.approx(7.0)
    assert pct == pytest.approx(10.0)


def test_withdrawal_is_not_drawdown():
    usd, pct = ms.max_drawdown([ev("transfer", -50.0, 1)], start_balance=100.0)
    assert usd == 0.0 and pct == 0.0


def test_deposit_after_loss_does_not_hide_the_loss():
    events = [ev("trade", -7.0, 1), ev("transfer", 100.0, 2), ev("trade", 3.0, 3)]
    usd, pct = ms.max_drawdown(events, start_balance=70.0)
    assert usd == pytest.approx(7.0)
    assert pct == pytest.approx(10.0)


def test_final_equity_adds_floating_drawdown():
    usd, pct = ms.max_drawdown([], start_balance=70.0, final_equity=63.0)
    assert usd == pytest.approx(7.0)
    assert pct == pytest.approx(10.0)


def test_window_start_balance_reconciles_with_current_balance():
    events = [ev("transfer", 70.0, 1), ev("trade", -7.0, 2)]
    assert ms.window_start_balance(63.0, events) == pytest.approx(0.0)


# ── daily_pnl_pct ────────────────────────────────────────────────────────────
def test_daily_pct_base_is_start_of_day_balance():
    total, base, pct = ms.daily_pnl_pct(balance=97.0, realized_today=-3.0, floating=0.0)
    assert total == pytest.approx(-3.0)
    assert base == pytest.approx(100.0)
    assert pct == pytest.approx(-3.0)


def test_daily_pct_with_deposit_today_counts_deposit_as_capital():
    # 70$ tushdi va 2$ yo'qotildi: balans 68, baza 70, -2.86%
    total, base, pct = ms.daily_pnl_pct(balance=68.0, realized_today=-2.0, floating=0.0)
    assert base == pytest.approx(70.0)
    assert pct == pytest.approx(-2.857, abs=0.001)


def test_daily_pct_includes_floating_and_never_divides_by_zero():
    total, base, pct = ms.daily_pnl_pct(balance=0.0, realized_today=0.0, floating=-1.0)
    assert total == pytest.approx(-1.0)
    assert base >= 1.0
    assert pct < 0
