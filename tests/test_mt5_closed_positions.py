"""MT5Client.get_closed_positions / get_server_utc_offset: deal tarixidan yopilgan
pozitsiyalar va broker server vaqti farqi (MetaTrader5 o'rniga soxta modul)."""

import time
from types import SimpleNamespace as NS

from tests.test_mt5_client_guard import add_accounts, make_client

BUY, SELL = 0, 1
IN, OUT = 0, 1


def d(pos, typ, entry, t, price, vol=0.01, profit=0.0, sym="EURUSD"):
    return NS(ticket=pos * 10 + entry, position_id=pos, type=typ, entry=entry,
              time=t, price=price, volume=vol, profit=profit, commission=0.0,
              swap=0.0, fee=0.0, symbol=sym)


def test_returns_closed_positions_and_skips_open_ones(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 700.0})
    add_accounts(client, [1001])
    now = int(time.time())
    fake.deals[1001] = [
        d(5, SELL, IN, now - 7200, 1.0680),
        d(5, BUY, OUT, now - 3600, 1.0702, profit=-2.2),
        d(6, SELL, IN, now - 600, 1.0690),  # hali ochiq
    ]
    fake.positions[1001] = [NS(ticket=6)]

    got = client.get_closed_positions(days=4)

    assert [p.position_id for p in got] == [5]
    assert got[0].side == "SELL" and got[0].pnl == -2.2


def test_returns_none_when_not_connected(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 700.0})
    client.db.settings["mt5_enabled"] = "0"
    assert client.get_closed_positions() is None
    assert client.get_server_utc_offset("EUR/USD") is None


def test_server_offset_from_fresh_tick(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 700.0})
    add_accounts(client, [1001])
    fake.symbol_info_tick = lambda name: NS(time=int(time.time()) + 2 * 3600, ask=1.1, bid=1.1)
    assert client.get_server_utc_offset("EUR/USD") == 2 * 3600


def test_server_offset_unknown_for_stale_tick(monkeypatch):
    client, fake = make_client(monkeypatch, {1001: 700.0})
    add_accounts(client, [1001])
    fake.symbol_info_tick = lambda name: NS(time=int(time.time()) + 2 * 3600 - 2400, ask=1.1, bid=1.1)
    assert client.get_server_utc_offset("EUR/USD") is None


def test_recent_close_is_found_despite_broker_clock_running_ahead_of_utc(monkeypatch):
    """Deal vaqti — server soati (UTC+2), `date_to` esa haqiqiy UTC. Oxirgi ~2 soat ichida
    yopilgan bitim `date_to=now` bilan oynadan tashqarida qoladi (MT5 ning ma'lum xususiyati),
    shuning uchun oyna kelajakka uzaytirilishi shart."""
    client, fake = make_client(monkeypatch, {1001: 700.0})
    add_accounts(client, [1001])
    now = int(time.time())
    server_now = now + 2 * 3600
    all_deals = [
        d(5, SELL, IN, server_now - 9000, 1.0680),
        d(5, BUY, OUT, server_now - 600, 1.0724, profit=-8.93),  # 10 daqiqa oldin yopilgan
    ]

    def history(frm, to):
        lo, hi = frm.timestamp(), to.timestamp()
        return [x for x in all_deals if lo <= x.time <= hi]

    fake.history_deals_get = history
    got = client.get_closed_positions(days=4)
    assert [p.position_id for p in got] == [5]
