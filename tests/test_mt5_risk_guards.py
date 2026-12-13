"""MT5Client.open_trade: $-SL aylanib o'tishi, kunlik byudjet va umumiy ochiq risk.

EURUSD (fake): 20 pip SL da 1 lot = $200, 0.01 lot = $2.
Standart sozlamalar: mt5_max_risk_pct=3, mt5_daily_dd_pct=3,
mt5_daily_dd_precheck=1, mt5_max_open_risk_pct=6.
"""

from types import SimpleNamespace as NS

import pytest

from tests.test_mt5_client_guard import (
    OUT,
    SELL,
    SL,
    TP,
    add_accounts,
    deal,
    make_client,
)


def position(volume, sl, entry=1.1000, side=0, symbol="EURUSD", ticket=1):
    return NS(
        ticket=ticket,
        symbol=symbol,
        type=side,
        volume=volume,
        price_open=entry,
        price_current=entry,
        sl=sl,
        tp=0.0,
        profit=0.0,
        magic=0,
        comment="",
    )


def setup(monkeypatch, balance, positions=None, deals=None, **settings):
    client, fake = make_client(monkeypatch, {1001: balance})
    add_accounts(client, [1001])
    for k, v in settings.items():
        client.db.set_setting(k, str(v))
    if positions is not None:
        fake.positions[1001] = positions
    if deals is not None:
        fake.deals[1001] = deals
    return client, fake


# ── $-SL risk limitini aylanib o'tmasligi kerak ─────────────────────────────
def test_dollar_sl_larger_than_cap_is_blocked(monkeypatch):
    # 0.01 lot, 20 pip = $2 (2.86% < 3%) o'tadi, lekin $5 SL = 7.1% bo'lardi.
    client, fake = setup(monkeypatch, 70.0, mt5_dollar_sl=5)

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert not res["ok"]
    assert "$" in res["error"] and "SL" in res["error"]
    assert fake.orders == []


def test_dollar_sl_within_cap_is_applied(monkeypatch):
    client, fake = setup(monkeypatch, 70.0, mt5_dollar_sl=2)

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert res["ok"]
    assert res["sl"] == pytest.approx(1.0982)  # 1.1002 - 2/(1*0.01)*0.00001


def test_dollar_sl_widened_by_broker_stops_level_is_rechecked(monkeypatch):
    client, fake = setup(monkeypatch, 70.0, mt5_dollar_sl=1)
    original = fake.symbol_info

    def with_stops_level(name):
        info = original(name)
        if info is not None:
            info.trade_stops_level = 1000  # 1000 punkt = 0.01 -> $10 xavf
        return info

    monkeypatch.setattr(fake, "symbol_info", with_stops_level)

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert not res["ok"]
    assert fake.orders == []


def test_dollar_tp_alone_does_not_trigger_sl_recheck(monkeypatch):
    client, fake = setup(monkeypatch, 70.0, mt5_dollar_tp=5)

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert res["ok"]
    assert res["sl"] == pytest.approx(SL)


# ── kunlik zarar byudjeti (oldindan tekshiruv) ───────────────────────────────
def test_trade_that_would_exceed_daily_budget_is_blocked(monkeypatch):
    # baza 101.5, limit 3% = $3.045, bugun -$1.5 -> qolgan $1.545 < yangi $2.00
    client, fake = setup(
        monkeypatch, 100.0, deals=[deal(SELL, OUT, profit=-1.5, pid=5)]
    )

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert not res["ok"]
    assert "byudjet" in res["error"]
    assert fake.orders == []


def test_trade_within_daily_budget_opens(monkeypatch):
    client, fake = setup(
        monkeypatch, 100.0, deals=[deal(SELL, OUT, profit=-0.5, pid=5)]
    )

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert res["ok"]
    assert len(fake.orders) == 1


def test_daily_precheck_can_be_switched_off(monkeypatch):
    client, fake = setup(
        monkeypatch,
        100.0,
        deals=[deal(SELL, OUT, profit=-1.5, pid=5)],
        mt5_daily_dd_precheck=0,
    )

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert res["ok"]


def test_daily_stats_expose_base(monkeypatch):
    client, _ = setup(monkeypatch, 100.0, deals=[deal(SELL, OUT, profit=-1.5, pid=5)])

    ok, _, stats = client.check_daily_drawdown()

    assert ok
    assert stats["base"] == pytest.approx(101.5)


# ── umumiy ochiq risk ────────────────────────────────────────────────────────
def test_total_open_risk_over_limit_is_blocked(monkeypatch):
    # ochiq: 0.03 lot * 20 pip = $6 (6%); yangi $2 -> 8% > 6%
    client, fake = setup(monkeypatch, 100.0, positions=[position(0.03, 1.0980)])

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert not res["ok"]
    assert "ochiq risk" in res["error"]
    assert fake.orders == []


def test_total_open_risk_exactly_at_limit_opens(monkeypatch):
    # $4 + $2 = 6% -> chegarada ruxsat
    client, fake = setup(monkeypatch, 100.0, positions=[position(0.02, 1.0980)])

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert res["ok"]


def test_limit_is_configurable(monkeypatch):
    client, fake = setup(
        monkeypatch,
        100.0,
        positions=[position(0.03, 1.0980)],
        mt5_max_open_risk_pct=10,
    )

    assert client.open_trade("EUR/USD", "buy", 0.01, SL, TP)["ok"]


def test_limit_zero_switches_guard_off(monkeypatch):
    client, fake = setup(
        monkeypatch,
        100.0,
        positions=[position(0.5, 1.0980)],
        mt5_max_open_risk_pct=0,
    )

    assert client.open_trade("EUR/USD", "buy", 0.01, SL, TP)["ok"]


def test_breakeven_position_adds_no_risk(monkeypatch):
    client, fake = setup(monkeypatch, 100.0, positions=[position(0.5, 1.1000)])

    assert client.open_trade("EUR/USD", "buy", 0.01, SL, TP)["ok"]


def test_sell_position_risk_is_counted(monkeypatch):
    sell = position(0.03, 1.1020, side=1)  # $6
    client, fake = setup(monkeypatch, 100.0, positions=[sell])

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert not res["ok"] and "ochiq risk" in res["error"]


def test_position_without_sl_counts_as_per_trade_cap(monkeypatch):
    # bitta SL siz pozitsiya = 3% ($3) + yangi $2 = 5% -> ruxsat
    client, _ = setup(monkeypatch, 100.0, positions=[position(0.01, 0.0)])
    assert client.open_trade("EUR/USD", "buy", 0.01, SL, TP)["ok"]

    # ikkita bo'lsa $6 + $2 = 8% -> blok
    client2, _ = setup(
        monkeypatch,
        100.0,
        positions=[position(0.01, 0.0, ticket=1), position(0.01, 0.0, ticket=2)],
    )
    res = client2.open_trade("EUR/USD", "buy", 0.01, SL, TP)
    assert not res["ok"] and "ochiq risk" in res["error"]


def test_unreadable_positions_fail_closed(monkeypatch):
    client, fake = setup(monkeypatch, 100.0)
    monkeypatch.setattr(fake, "positions_get", lambda ticket=None: None)

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert not res["ok"]
    assert "pozitsiya" in res["error"].lower()
    assert fake.orders == []


def test_unreadable_positions_ignored_when_guard_off(monkeypatch):
    client, fake = setup(monkeypatch, 100.0, mt5_max_open_risk_pct=0)
    monkeypatch.setattr(fake, "positions_get", lambda ticket=None: None)

    assert client.open_trade("EUR/USD", "buy", 0.01, SL, TP)["ok"]


def test_each_account_is_judged_by_its_own_positions(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 100.0, 1002: 100.0})
    add_accounts(client, [1001, 1002])
    fake.positions[1001] = [position(0.05, 1.0980)]  # $10 = 10% -> blok
    fake.positions[1002] = []

    res = client.open_trade_all_accounts("EUR/USD", "buy", 0.01, SL, TP)

    by_login = {r["login"]: r for r in res}
    assert not by_login[1001]["ok"] and "ochiq risk" in by_login[1001]["error"]
    assert by_login[1002]["ok"]
    assert [lg for lg, _ in fake.orders] == [1002]
