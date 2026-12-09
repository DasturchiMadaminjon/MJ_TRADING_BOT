"""MT5Client: har hisob uchun alohida lot, risk himoyasi va depozitga chidamli
statistika. MetaTrader5 o'rniga soxta modul ishlatiladi (Windows kerak emas).
"""

import sqlite3
import threading
import time
from types import SimpleNamespace as NS

import pytest

from utils import mt5_client as mc

BUY, SELL, BALANCE = 0, 1, 2
IN, OUT = 0, 1


def deal(type_=SELL, entry=OUT, profit=0.0, pid=1, t=None, commission=0.0):
    return NS(
        type=type_,
        entry=entry,
        profit=profit,
        position_id=pid,
        time=int(t if t is not None else time.time()),
        commission=commission,
        swap=0.0,
        fee=0.0,
    )


class FakeDB:
    def __init__(self):
        self.conn = sqlite3.connect(":memory:")
        self.settings = {"mt5_enabled": "1"}

    def _execute_query(self, query, params=(), is_fetch=False):
        cur = self.conn.execute(query, params)
        self.conn.commit()
        return cur.fetchall() if is_fetch else None

    def get_setting(self, key, default=""):
        return self.settings.get(key, default)

    def set_setting(self, key, value):
        self.settings[key] = str(value)


class FakeMT5:
    ORDER_FILLING_FOK = 0
    ORDER_FILLING_IOC = 1
    ORDER_FILLING_RETURN = 2
    ORDER_TYPE_BUY = 0
    ORDER_TYPE_SELL = 1
    ORDER_TIME_GTC = 0
    TRADE_ACTION_DEAL = 1
    TRADE_RETCODE_DONE = 10009
    POSITION_TYPE_BUY = 0

    def __init__(self, balances):
        self.accounts = {
            login: NS(
                login=login,
                server="S",
                name="n",
                company="c",
                currency="USD",
                leverage=500,
                trade_mode=2,
                balance=bal,
                equity=bal,
                margin=0.0,
                margin_free=bal,
                margin_level=0.0,
                profit=0.0,
            )
            for login, bal in balances.items()
        }
        self.current = next(iter(balances))
        self.deals = {}
        self.positions = {}
        self.orders = []

    def initialize(self, *args, **kw):
        if kw.get("login") in self.accounts:
            self.current = kw["login"]
        return True

    def shutdown(self):
        return True

    def login(self, login, password=None, server=None):
        if login not in self.accounts:
            return False
        self.current = login
        return True

    def last_error(self):
        return (1, "fake")

    def account_info(self):
        return self.accounts[self.current]

    def symbol_info(self, name):
        if name != "EURUSD":
            return None
        return NS(
            name="EURUSD",
            digits=5,
            spread=10,
            point=0.00001,
            trade_tick_size=0.00001,
            trade_tick_value=1.0,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
            filling_mode=1,
        )

    def symbol_select(self, name, flag):
        return True

    def symbols_get(self):
        return []

    def symbol_info_tick(self, name):
        return NS(ask=1.1002, bid=1.1000)

    def history_deals_get(self, a, b):
        return self.deals.get(self.current, [])

    def positions_get(self, ticket=None):
        return self.positions.get(self.current, [])

    def order_send(self, req):
        self.orders.append((self.current, req))
        return NS(
            retcode=self.TRADE_RETCODE_DONE,
            order=1000 + len(self.orders),
            price=req["price"],
            comment="ok",
        )


def make_client(monkeypatch, balances):
    fake = FakeMT5(balances)
    monkeypatch.setattr(mc, "mt5", fake)
    monkeypatch.setattr(mc, "MT5_AVAILABLE", True)
    client = mc.MT5Client(FakeDB())
    return client, fake


def add_accounts(client, logins):
    for i, login in enumerate(logins):
        client.add_or_update_account(login, "pw", "S", set_active=(i == 0))


SL, TP = 1.0982, 1.1042  # BUY @1.1002, SL masofa = 20 pip


# ── har hisobga o'z kapitaliga mos lot ───────────────────────────────────────
def test_each_account_gets_lot_for_its_own_equity(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 70.0})
    add_accounts(client, [1001, 1002])

    res = client.open_trade_all_accounts("EUR/USD", "buy", None, SL, TP, risk_perc=2.0)

    by_login = {r["login"]: r for r in res}
    assert by_login[1001]["ok"] and by_login[1001]["volume"] == pytest.approx(0.06)
    assert not by_login[1002]["ok"]
    assert "Lot hisoblanmadi" in by_login[1002]["error"]
    assert [(lg, rq["volume"]) for lg, rq in fake.orders] == [(1001, 0.06)]


def test_same_fixed_lot_is_blocked_on_small_account(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 70.0})
    add_accounts(client, [1001, 1002])

    res = client.open_trade_all_accounts("EUR/USD", "buy", 0.06, SL, TP)

    by_login = {r["login"]: r for r in res}
    assert by_login[1001]["ok"]
    assert not by_login[1002]["ok"]
    assert "Risk limiti" in by_login[1002]["error"]
    assert [lg for lg, _ in fake.orders] == [1001]


def test_first_test_trade_001_lot_is_allowed_on_70_usd(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 70.0})
    add_accounts(client, [1001])

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert res["ok"] and res["volume"] == pytest.approx(0.01)
    assert len(fake.orders) == 1


def test_trade_without_sl_is_refused(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0})
    add_accounts(client, [1001])

    res = client.open_trade("EUR/USD", "buy", 0.01, 0.0, TP)

    assert not res["ok"] and "SL" in res["error"]
    assert fake.orders == []


def test_missing_lot_and_risk_is_an_error(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0})
    add_accounts(client, [1001])

    res = client.open_trade("EUR/USD", "buy", None, SL, TP)

    assert not res["ok"]
    assert fake.orders == []


def test_cap_is_configurable(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 70.0})
    add_accounts(client, [1001])
    client.db.set_setting("mt5_max_risk_pct", "1.0")

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    assert not res["ok"] and "Risk limiti" in res["error"]


# ── calculate_lot ────────────────────────────────────────────────────────────
def test_calculate_lot_floors_and_rejects_below_min(monkeypatch):
    client, _ = make_client(monkeypatch, {1001: 600.0})
    add_accounts(client, [1001])
    assert client.calculate_lot("EUR/USD", 1.1002, SL, 2.0) == pytest.approx(0.06)
    assert client.calculate_lot("EUR/USD", 1.1002, SL, 0.1) is None


def test_calculate_lot_uses_lower_of_balance_and_equity(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0})
    add_accounts(client, [1001])
    fake.accounts[1001].equity = 300.0
    assert client.calculate_lot("EUR/USD", 1.1002, SL, 2.0) == pytest.approx(0.03)


def test_calculate_lot_zero_sl_distance_is_none(monkeypatch):
    client, _ = make_client(monkeypatch, {1001: 600.0})
    add_accounts(client, [1001])
    assert client.calculate_lot("EUR/USD", 1.1002, 1.1002, 2.0) is None


# ── kunlik zarar limiti va depozit ───────────────────────────────────────────
def test_daily_guard_ignores_deposit_flagged_as_out(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 68.0})
    add_accounts(client, [1001])
    fake.deals[1001] = [
        deal(BALANCE, OUT, profit=70.0, pid=0),
        deal(SELL, OUT, profit=-2.0, pid=5),
    ]

    ok, _, stats = client.check_daily_drawdown()

    assert stats["closed_pnl"] == pytest.approx(-2.0)
    assert stats["dd_pct"] == pytest.approx(2.86, abs=0.01)
    assert ok  # 2.86% < 3% limit


def test_daily_guard_blocks_at_limit(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 67.8})
    add_accounts(client, [1001])
    fake.deals[1001] = [
        deal(BALANCE, OUT, profit=70.0, pid=0),
        deal(SELL, OUT, profit=-2.2, pid=5),
    ]

    ok, msg, stats = client.check_daily_drawdown()

    assert not ok and "limiti" in msg
    assert stats["dd_pct"] == pytest.approx(3.14, abs=0.01)

    res = client.open_trade("EUR/USD", "buy", 0.01, SL, TP)
    assert not res["ok"]


# ── hisobot (analytics) ──────────────────────────────────────────────────────
def test_analytics_not_polluted_by_deposit(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 63.0})
    now = int(time.time())
    fake.deals[1001] = [
        deal(BALANCE, OUT, profit=70.0, pid=0, t=now - 30),
        deal(BUY, IN, pid=11, t=now - 20),
        deal(SELL, OUT, profit=-7.0, pid=11, t=now - 10),
    ]

    data = client.get_account_analytics(days=30)

    st = data["stats_30d"]
    assert data["connected"]
    assert st["trades"] == 1 and st["wins"] == 0 and st["losses"] == 1
    assert st["net_profit"] == pytest.approx(-7.0)
    assert st["win_rate"] == 0.0
    assert st["max_dd_usd"] == pytest.approx(7.0)
    assert st["max_dd_pct"] == pytest.approx(10.0)
    assert st["today_pnl"] == pytest.approx(-7.0)
    assert data["daily_pnl"] == pytest.approx(-7.0)
    assert data["daily_dd_pct"] == pytest.approx(-10.0)


def test_analytics_partial_close_counts_once(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 105.0})
    now = int(time.time())
    fake.deals[1001] = [
        deal(BUY, IN, pid=21, t=now - 5000),
        deal(SELL, OUT, profit=3.0, pid=21, t=now - 4000),
        deal(SELL, OUT, profit=2.0, pid=21, t=now - 3000),
    ]

    st = client.get_account_analytics(days=30)["stats_30d"]

    assert st["trades"] == 1 and st["wins"] == 1
    assert st["net_profit"] == pytest.approx(5.0)


# ── ikki hisobli avto-savdo: takroriy tekshiruv, qulf, sessiya ───────────────
def position(symbol="EURUSD", type_=0, ticket=500):
    return NS(
        ticket=ticket,
        symbol=symbol,
        type=type_,
        volume=0.01,
        price_open=1.1,
        price_current=1.1,
        sl=1.09,
        tp=1.12,
        profit=0.0,
        magic=272026,
        comment="",
    )


def account_id(client, login):
    return next(a["id"] for a in client.list_accounts() if a["login"] == login)


def test_duplicate_check_is_per_account(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 600.0})
    add_accounts(client, [1001, 1002])
    fake.positions[1001] = [position()]  # BUY EURUSD faqat 1001 da bor

    res = client.open_trade_all_accounts(
        "EUR/USD", "buy", None, SL, TP, risk_perc=2.0, check_duplicates=True
    )

    by = {r["login"]: r for r in res}
    assert not by[1001]["ok"] and "takroriy" in by[1001]["error"]
    assert by[1002]["ok"]
    assert [lg for lg, _ in fake.orders] == [1002]


def test_duplicates_are_not_checked_unless_asked(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 600.0})
    add_accounts(client, [1001, 1002])
    fake.positions[1001] = [position()]
    fake.positions[1002] = [position()]

    res = client.open_trade_all_accounts("EUR/USD", "buy", None, SL, TP, risk_perc=2.0)

    assert all(r["ok"] for r in res)  # 1-Click xulqi o'zgarmagan


@pytest.mark.parametrize(
    "limit, blocked",
    [(None, True), ("1", True), ("2", False), ("0", False)],
)
def test_duplicate_limit_setting(monkeypatch, limit, blocked):
    client, fake = make_client(monkeypatch, {1001: 600.0})
    add_accounts(client, [1001])
    fake.positions[1001] = [position()]
    if limit is not None:
        client.db.set_setting("mt5_max_pos_per_symbol", limit)

    note = client.duplicate_position_note("EUR/USD", "buy")

    assert bool(note) is blocked
    if blocked:
        assert "takroriy" in note


def test_duplicate_ignores_other_side_and_other_symbol(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0})
    add_accounts(client, [1001])
    fake.positions[1001] = [position(type_=1), position("USDCAD", 0, ticket=501)]

    assert client.duplicate_position_note("EUR/USD", "buy") == ""


def test_result_carries_account_id_and_active_flag(monkeypatch):
    client, _ = make_client(monkeypatch, {1001: 600.0, 1002: 600.0})
    add_accounts(client, [1001, 1002])

    res = client.open_trade_all_accounts("EUR/USD", "buy", None, SL, TP, risk_perc=2.0)

    by = {r["login"]: r for r in res}
    assert by[1001]["is_active"] is True and by[1002]["is_active"] is False
    assert by[1001]["account_id"] == account_id(client, 1001)
    assert by[1002]["account_id"] == account_id(client, 1002)


def test_active_account_is_restored_after_multi_trade(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 600.0})
    add_accounts(client, [1001, 1002])

    client.open_trade_all_accounts("EUR/USD", "buy", None, SL, TP, risk_perc=2.0)

    assert fake.current == 1001


def test_one_account_crash_does_not_stop_others_and_restores_active(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 600.0, 1003: 600.0})
    add_accounts(client, [1001, 1002, 1003])
    real_open = client.open_trade

    def flaky(*args, **kwargs):
        if fake.current == 1002:
            raise RuntimeError("boom")
        return real_open(*args, **kwargs)

    monkeypatch.setattr(client, "open_trade", flaky)

    res = client.open_trade_all_accounts("EUR/USD", "buy", None, SL, TP, risk_perc=2.0)

    by = {r["login"]: r for r in res}
    assert by[1001]["ok"] and by[1003]["ok"]
    assert not by[1002]["ok"] and "boom" in by[1002]["error"]
    assert fake.current == 1001


def test_all_auto_copy_off_falls_back_to_active_account(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 600.0})
    add_accounts(client, [1001, 1002])
    for a in client.list_accounts():
        client.toggle_auto_copy(a["id"])

    res = client.open_trade_all_accounts("EUR/USD", "buy", None, SL, TP, risk_perc=2.0)

    assert len(res) == 1 and res[0]["ok"]
    assert [lg for lg, _ in fake.orders] == [1001]


def test_other_threads_wait_while_accounts_are_switching(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 600.0})
    add_accounts(client, [1001, 1002])
    seen, threads = [], []
    real_order_send = fake.order_send

    def order_send(req):
        if fake.current == 1002 and not threads:
            t = threading.Thread(
                target=lambda: seen.append(client.get_account_info()["login"])
            )
            threads.append(t)
            t.start()
            time.sleep(0.2)  # qulf bo'lmasa, t shu yerda 1002 ni ko'rib bo'lardi
        return real_order_send(req)

    fake.order_send = order_send

    client.open_trade_all_accounts("EUR/USD", "buy", None, SL, TP, risk_perc=2.0)
    threads[0].join(timeout=5)

    assert seen == [1001]  # qulf: savdo tugab, faol hisobga qaytgach


def test_account_session_switches_and_restores(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 70.0})
    add_accounts(client, [1001, 1002])

    with client.account_session(account_id(client, 1002)) as (ok, _msg):
        assert ok and fake.current == 1002

    assert fake.current == 1001


def test_account_session_restores_even_on_error(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 70.0})
    add_accounts(client, [1001, 1002])

    with pytest.raises(ValueError):
        with client.account_session(account_id(client, 1002)):
            raise ValueError("x")

    assert fake.current == 1001


def test_account_session_reports_unknown_account(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0})
    add_accounts(client, [1001])

    with client.account_session(999) as (ok, msg):
        assert not ok and "topilmadi" in msg

    assert fake.current == 1001


def test_account_session_blocks_other_threads(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 600.0, 1002: 70.0})
    add_accounts(client, [1001, 1002])
    seen = []

    with client.account_session(account_id(client, 1002)):
        t = threading.Thread(
            target=lambda: seen.append(client.get_account_info()["login"])
        )
        t.start()
        time.sleep(0.2)
    t.join(timeout=5)

    assert seen == [1001]
