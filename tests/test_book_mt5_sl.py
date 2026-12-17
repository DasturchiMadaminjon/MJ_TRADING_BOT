"""Kitob: "ALWAYS use stop loss" (SNB 2015 misoli). Stop-Losssiz savdo MT5 ga umuman yuborilmasin."""

import pytest

from tests.test_mt5_client_guard import SL, TP, add_accounts, make_client


@pytest.mark.parametrize("bad_sl", [0, 0.0, None, -1.0, "", "yo'q"])
def test_trade_without_a_valid_stop_loss_is_refused(monkeypatch, bad_sl):
    client, fake = make_client(monkeypatch, {1001: 1000.0})
    add_accounts(client, [1001])

    res = client.open_trade("EUR/USD", "buy", 0.01, bad_sl, TP)

    assert res["ok"] is False
    assert "Stop-Loss" in res["error"]
    assert fake.orders == []


def test_auto_copy_path_is_covered_too(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 1000.0})
    add_accounts(client, [1001])

    results = client.open_trade_all_accounts(
        "EUR/USD", "buy", None, 0, TP, risk_perc=1.0
    )

    assert all(not r["ok"] and "Stop-Loss" in r["error"] for r in results)
    assert fake.orders == []


def test_valid_stop_loss_still_trades(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 1000.0})
    add_accounts(client, [1001])

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert res["ok"] is True
    assert len(fake.orders) == 1
