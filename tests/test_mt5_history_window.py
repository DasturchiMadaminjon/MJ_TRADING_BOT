"""MT5 tarix oynasi: deal vaqti broker SERVER soatida (UTC dan oldinda), shuning uchun
`date_to = hozirgi UTC` oxirgi ~2 soatdagi bitimlarni qirqib tashlaydi.

Natija: kunlik/haftalik zarar chegarasi va statistika yaqinda yopilgan zararni ko'rmaydi.
Bu testlarda tarix API si oraliq bo'yicha filtrlaydi (haqiqiy terminal kabi).
"""

import time
from types import SimpleNamespace as NS

import pytest

from tests.test_mt5_client_guard import add_accounts, make_client
from utils import mt5_client as mc

SELL, BUY = 1, 0
IN, OUT = 0, 1
SERVER_AHEAD = 2 * 3600  # broker serveri UTC+2


def recent_loss(profit=-2.0, pid=5, magic=0, ago=600):
    """`ago` soniya oldin yopilgan bitim; vaqt — server soatida (UTC + 2h)."""
    t = int(time.time()) + SERVER_AHEAD - ago
    return NS(type=SELL, entry=OUT, profit=profit, position_id=pid, time=t,
              commission=0.0, swap=0.0, fee=0.0, magic=magic, symbol="EURUSD", price=1.0, volume=0.01)


def opening(pid=5, magic=0, ago=7200):
    t = int(time.time()) + SERVER_AHEAD - ago
    return NS(type=BUY, entry=IN, profit=0.0, position_id=pid, time=t,
              commission=0.0, swap=0.0, fee=0.0, magic=magic, symbol="EURUSD", price=1.0, volume=0.01)


def install_range_filtering_history(fake, deals):
    def history(frm, to):
        lo, hi = frm.timestamp(), to.timestamp()
        return [d for d in deals if lo <= d.time <= hi]

    fake.history_deals_get = history


@pytest.fixture
def conn(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 700.0})
    add_accounts(client, [1001])
    return client, fake


def test_history_window_end_reaches_beyond_server_clock():
    now = mc.datetime.now(mc.timezone.utc)
    assert mc.history_window_end(now).timestamp() >= now.timestamp() + SERVER_AHEAD + 3600


def test_daily_drawdown_sees_loss_closed_minutes_ago(conn):
    client, fake = conn
    install_range_filtering_history(fake, [recent_loss(-2.0)])
    _, _, stats = client.check_daily_drawdown()
    assert stats["closed_pnl"] == pytest.approx(-2.0)


def test_weekly_drawdown_sees_loss_closed_minutes_ago(conn):
    client, fake = conn
    install_range_filtering_history(fake, [recent_loss(-3.0)])
    _, _, stats = client.check_weekly_drawdown()
    assert stats["total_week_pnl"] == pytest.approx(-3.0)


def test_magic_summary_counts_loss_closed_minutes_ago(conn):
    client, fake = conn
    install_range_filtering_history(fake, [recent_loss(-3.0, magic=7)])
    res = client.get_deals_summary_by_magic(7, days=7)
    assert (res["trades"], res["wins"], res["profit"]) == (1, 0, -3.0)


def test_magic_summary_when_not_connected_does_not_touch_mt5(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 700.0})
    client.db.settings["mt5_enabled"] = "0"

    def boom(*a):
        raise AssertionError("ulanmagan MT5 dan tarix so'ralmasligi kerak")

    fake.history_deals_get = boom
    assert client.get_deals_summary_by_magic(7)["connected"] is False


def test_analytics_includes_loss_closed_minutes_ago(conn):
    client, fake = conn
    install_range_filtering_history(fake, [opening(), recent_loss(-4.0)])
    res = client.get_account_analytics(days=30)
    assert res.get("connected"), res
    st = res["stats_30d"]
    assert st["trades"] == 1 and st["net_profit"] == pytest.approx(-4.0)
    assert res["daily_pnl"] == pytest.approx(-4.0)


def test_close_by_magic_reports_failure_when_mt5_is_not_connected(monkeypatch):
    """Ulanmagan MT5 da "ochiq bitimlar yo'q" (True) deb aytish yolg'on xotirjamlik beradi."""
    client, _ = make_client(monkeypatch, {1001: 700.0})
    client.db.settings["mt5_enabled"] = "0"
    ok, msg = client.close_positions_by_magic(7)
    assert ok is False and "ulanmagan" in msg
