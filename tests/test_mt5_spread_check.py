"""MT5Client: spread tekshiruvi va savdo ochish (soxta MetaTrader5 moduli bilan)."""

import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils import mt5_client  # noqa: E402
from utils.mt5_client import MT5Client  # noqa: E402


class FakeDB:
    def __init__(self, **settings):
        self.settings = {"mt5_enabled": "1", **settings}

    def get_setting(self, key, default=""):
        return self.settings.get(key, default)

    def set_setting(self, key, value):
        self.settings[key] = value

    def _execute_query(self, sql, params=(), is_fetch=False):
        return [(1,)] if is_fetch else None


class FakeMT5:
    TRADE_ACTION_DEAL = 1
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1
    ORDER_TIME_GTC = 0
    ORDER_FILLING_IOC, ORDER_FILLING_FOK, ORDER_FILLING_RETURN = 1, 0, 2
    TRADE_RETCODE_DONE = 10009

    def __init__(self, symbol, info, tick, balance, equity):
        self.symbol, self.info, self.tick = symbol, info, tick
        self.acc = SimpleNamespace(balance=balance, equity=equity, profit=0.0)
        self.sent = []

    def symbol_info(self, name):
        return self.info if name == self.symbol else None

    def symbol_info_tick(self, name):
        return self.tick if name == self.symbol else None

    def symbol_select(self, name, flag):
        return True

    def symbols_get(self):
        return []

    def account_info(self):
        return self.acc

    def positions_get(self, ticket=None):
        return ()

    def order_send(self, req):
        self.sent.append(req)
        return SimpleNamespace(
            retcode=self.TRADE_RETCODE_DONE, order=1001, price=req["price"], comment=""
        )

    def last_error(self):
        return (0, "ok")


def forex_info(spread_points):
    return SimpleNamespace(
        digits=5,
        point=0.00001,
        spread=spread_points,
        trade_tick_size=0.00001,
        trade_tick_value_loss=0.1,
        trade_tick_value=0.1,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
        filling_mode=2,
        trade_stops_level=0,
    )


def btc_info():
    # XM BTCUSD: 1 lot = 1 BTC, tick 0.01 -> tick qiymati $0.01; spread 4000 point = $40
    return SimpleNamespace(
        digits=2,
        point=0.01,
        spread=4000,
        trade_tick_size=0.01,
        trade_tick_value_loss=0.01,
        trade_tick_value=0.01,
        volume_min=0.01,
        volume_max=100.0,
        volume_step=0.01,
        filling_mode=2,
        trade_stops_level=0,
    )


def make_client(monkeypatch, fake, **settings):
    monkeypatch.setattr(mt5_client, "mt5", fake)
    monkeypatch.setattr(mt5_client, "MT5_AVAILABLE", True)
    client = MT5Client(FakeDB(**settings))
    monkeypatch.setattr(client, "check_daily_drawdown", lambda: (True, "OK", {}))
    # haftalik / umumiy drawdown himoyasi bu testlarda tekshirilmaydi (alohida testlari bor)
    monkeypatch.setattr(client, "check_weekly_drawdown", lambda: (True, "OK", {}))
    monkeypatch.setattr(client, "check_total_drawdown", lambda: (True, "OK", {}))
    return client


def btc_world(balance, equity):
    tick = SimpleNamespace(bid=48600.0, ask=48640.0)
    return FakeMT5("BTCUSD", btc_info(), tick, balance, equity)


def test_btc_check_spread_ex_passes_for_a_40_dollar_spread(monkeypatch):
    client = make_client(
        monkeypatch, btc_world(612.0, 612.0), mt5_max_spread_pips="5.0"
    )
    v = client.check_spread_ex("BTCUSD", sl_distance=2743.0)
    assert v.ok is True and v.kind == "crypto"


def test_legacy_check_spread_keeps_its_three_value_shape(monkeypatch):
    tick = SimpleNamespace(bid=1.1, ask=1.10012)
    fake = FakeMT5("EURUSD", forex_info(12), tick, 1000.0, 1000.0)
    client = make_client(monkeypatch, fake, mt5_max_spread_pips="3.5")
    assert client.check_spread("EURUSD") == (True, 1.2, 3.5)


def test_the_real_btc_signal_is_refused_for_the_lot_not_for_the_spread(monkeypatch):
    """Foydalanuvchi xabari: $612 hisob, SL $2743, 2% risk -> min lot 0.01 sig'maydi."""
    fake = btc_world(613.73, 612.16)
    client = make_client(monkeypatch, fake, mt5_max_spread_pips="5.0")
    res = client.open_trade("BTC/USDT", "sell", None, 51343.0, 41877.0, risk_perc=2.0)
    assert res["ok"] is False
    assert "Spread" not in res["error"]
    assert "Lot hisoblanmadi" in res["error"] and "minimal lot" in res["error"]
    assert fake.sent == []


def test_btc_trade_opens_when_the_account_is_big_enough(monkeypatch):
    fake = btc_world(5000.0, 5000.0)
    client = make_client(monkeypatch, fake, mt5_max_spread_pips="5.0")
    res = client.open_trade("BTC/USDT", "sell", None, 51343.0, 41877.0, risk_perc=2.0)
    assert res["ok"] is True, res
    assert fake.sent[0]["volume"] == 0.03  # $100 / $2743 = 0.036 -> 0.03


def test_forex_spread_limit_still_blocks_with_the_pip_message(monkeypatch):
    tick = SimpleNamespace(bid=1.1, ask=1.10060)
    fake = FakeMT5("EURUSD", forex_info(60), tick, 5000.0, 5000.0)
    client = make_client(monkeypatch, fake, mt5_max_spread_pips="3.5")
    res = client.open_trade("EUR/USD", "buy", None, 1.098, 1.104, risk_perc=1.0)
    assert res["ok"] is False
    assert (
        "Spread juda katta" in res["error"] and "pip (limit: 3.5 pip)" in res["error"]
    )
    assert fake.sent == []
