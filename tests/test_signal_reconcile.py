"""utils/signal_reconcile.py: MT5 yopilgan bitimlarini PENDING signalga bog'lash.

Muammo: virtual monitor faqat signalning ASL SL/TP1 darajasiga qaraydi. Foydalanuvchi
yangilikdan keyin SL ni qo'lda o'zgartirsa, bitim MT5 da zarar bilan yopiladi, lekin
narx asl SL ga tegmaydi — signal abadiy PENDING qoladi. Endi natija MT5 deal tarixidan olinadi.
"""

from types import SimpleNamespace as NS

import pytest

from utils import signal_reconcile as sr

DEAL_BUY, DEAL_SELL, DEAL_BALANCE = 0, 1, 2
IN, OUT = 0, 1

T0 = 1_797_000_000  # signal vaqti (epoch, UTC)
H = 3600


def deal(pos, typ, entry, t, price, vol=0.01, profit=0.0, comm=0.0, swap=0.0, sym="EURUSD"):
    return NS(
        ticket=pos * 10 + entry, position_id=pos, type=typ, entry=entry, time=t,
        price=price, volume=vol, profit=profit, commission=comm, swap=swap, fee=0.0,
        symbol=sym,
    )


def sell_trade(pos=501, t_open=T0 + 300, p_open=1.0680, t_close=T0 + 3 * H,
               p_close=1.0702, profit=-2.2, sym="EURUSD"):
    """SELL: IN deal = SELL, OUT deal = BUY."""
    return [
        deal(pos, DEAL_SELL, IN, t_open, p_open, sym=sym, comm=-0.07),
        deal(pos, DEAL_BUY, OUT, t_close, p_close, profit=profit, sym=sym),
    ]


def signal(**kw):
    base = dict(id=7, symbol="EUR/USD", direction="SELL", entry=1.0678, sl=1.0745,
                tp1=1.0610, ts=T0)
    base.update(kw)
    return base


# ── symbol normalizatsiya ────────────────────────────────────────────────────
@pytest.mark.parametrize("a,b", [
    ("EUR/USD", "EURUSD"), ("EUR/USD", "EURUSDm"), ("EUR/USD", "EURUSD.r"),
    ("eurusd", "EUR/USD"), ("XAU/USD", "XAUUSD#"),
])
def test_symbols_match_broker_variants(a, b):
    assert sr.symbols_match(a, b)


@pytest.mark.parametrize("a,b", [("EUR/USD", "EURGBP"), ("EUR/USD", "GBPUSD"), ("", "EURUSD")])
def test_symbols_do_not_match_other_pairs(a, b):
    assert not sr.symbols_match(a, b)


# ── deallardan yopilgan pozitsiyalar ─────────────────────────────────────────
def test_build_closed_positions_basic_sell():
    pos = sr.build_closed_positions(sell_trade())
    assert len(pos) == 1
    p = pos[0]
    assert (p.position_id, p.side, p.symbol) == (501, "SELL", "EURUSD")
    assert p.open_price == pytest.approx(1.0680)
    assert p.close_price == pytest.approx(1.0702)
    # sof natija: profit + komissiya
    assert p.pnl == pytest.approx(-2.27)


def test_partial_closes_are_one_position_with_weighted_close_price():
    deals = [
        deal(9, DEAL_BUY, IN, T0, 1.0000, vol=0.02),
        deal(9, DEAL_SELL, OUT, T0 + 600, 1.0010, vol=0.01, profit=1.0),
        deal(9, DEAL_SELL, OUT, T0 + 1200, 1.0030, vol=0.01, profit=3.0),
    ]
    (p,) = sr.build_closed_positions(deals)
    assert p.side == "BUY"
    assert p.close_price == pytest.approx(1.0020)
    assert p.pnl == pytest.approx(4.0)
    assert p.close_time == T0 + 1200


def test_open_positions_balance_deals_and_orphan_outs_are_ignored():
    deals = (
        sell_trade(pos=1)
        + [deal(2, DEAL_SELL, IN, T0, 1.0)]  # hali ochiq
        + [deal(3, DEAL_BALANCE, IN, T0, 0.0, profit=100.0)]  # depozit
        + [deal(4, DEAL_BUY, OUT, T0, 1.0, profit=5.0)]  # IN deal oynadan tashqarida
    )
    got = sr.build_closed_positions(deals, open_position_ids={2})
    assert [p.position_id for p in got] == [1]


# ── signalga moslash ─────────────────────────────────────────────────────────
def test_match_finds_manual_trade_closed_after_sl_change():
    (p,) = sr.build_closed_positions(sell_trade())
    assert sr.match_signal(signal(), [p], claimed=set()) == p


def test_match_requires_same_direction():
    (p,) = sr.build_closed_positions(sell_trade())
    assert sr.match_signal(signal(direction="BUY"), [p], claimed=set()) is None


def test_match_requires_same_symbol():
    (p,) = sr.build_closed_positions(sell_trade(sym="GBPUSD"))
    assert sr.match_signal(signal(), [p], claimed=set()) is None


def test_match_skips_claimed_positions():
    (p,) = sr.build_closed_positions(sell_trade())
    assert sr.match_signal(signal(), [p], claimed={501}) is None


def test_match_ignores_trade_opened_long_before_signal():
    (p,) = sr.build_closed_positions(sell_trade(t_open=T0 - 2 * H, t_close=T0 + H))
    assert sr.match_signal(signal(), [p], claimed=set()) is None


def test_match_ignores_trade_opened_after_signal_expired():
    late = T0 + sr.MAX_SIGNAL_AGE_SEC + 600
    (p,) = sr.build_closed_positions(sell_trade(t_open=late, t_close=late + H))
    assert sr.match_signal(signal(), [p], claimed=set()) is None


def test_match_rejects_far_entry_price():
    # kirish narxi signaldan juda uzoq (> 1.5 risk masofasi) — boshqa g'oya
    (p,) = sr.build_closed_positions(sell_trade(p_open=1.1000, p_close=1.1020))
    assert sr.match_signal(signal(), [p], claimed=set()) is None


def test_match_prefers_earliest_open_after_signal():
    a = sell_trade(pos=1, t_open=T0 + 600, t_close=T0 + 2 * H)
    b = sell_trade(pos=2, t_open=T0 + H, t_close=T0 + 2 * H)
    got = sr.match_signal(signal(), sr.build_closed_positions(a + b), claimed=set())
    assert got.position_id == 1


def test_server_offset_shifts_deal_times_to_utc():
    # broker serveri UTC+2: deal vaqtlari 2 soat "oldinda"
    off = 2 * H
    deals = sell_trade(t_open=T0 + 300 + off, t_close=T0 + 3 * H + off)
    (p,) = sr.build_closed_positions(deals)
    # offset bilan: signaldan keyin (tolerance kichik) — mos keladi
    assert sr.match_signal(signal(), [p], claimed=set(), server_offset_sec=off) == p


def test_unknown_offset_uses_wide_tolerance():
    off = 3 * H
    deals = sell_trade(t_open=T0 + 300 + off, t_close=T0 + 5 * H + off)
    (p,) = sr.build_closed_positions(deals)
    assert sr.match_signal(signal(), [p], claimed=set(), server_offset_sec=None) == p


def test_signal_without_sl_cannot_be_matched():
    (p,) = sr.build_closed_positions(sell_trade())
    assert sr.match_signal(signal(sl=None), [p], claimed=set()) is None


# ── natijani aniqlash ────────────────────────────────────────────────────────
def test_classify_manual_sl_loss_is_negative_fraction_of_r():
    (p,) = sr.build_closed_positions(sell_trade())
    label, r = sr.classify(signal(), p)
    assert label == "LOSS (MT5)"
    # narx zarari 0.0022, asl risk 0.0067 -> -0.33R
    assert r == pytest.approx(-0.33, abs=0.01)


def test_classify_sell_win_uses_money_result():
    (p,) = sr.build_closed_positions(
        sell_trade(p_close=1.0610, profit=6.8, t_close=T0 + 5 * H))
    label, r = sr.classify(signal(), p)
    assert label == "WIN (MT5)"
    assert r == pytest.approx(1.04, abs=0.01)


def test_classify_flat_trade_is_breakeven():
    (p,) = sr.build_closed_positions(sell_trade(p_close=1.0680, profit=0.0))
    # komissiya -0.07 qoladi, lekin BE chegarasidan kichik emas -> pnl bo'yicha LOSS bo'lmasligi uchun
    label, _ = sr.classify(signal(), p, breakeven_eps=0.10)
    assert label == "BE (MT5)"


# ── server vaqt farqi ────────────────────────────────────────────────────────
def test_estimate_server_offset_rounds_to_quarter_hour():
    now = 1_797_000_000.0
    assert sr.estimate_server_offset(now + 2 * H + 20, now) == 2 * H


def test_estimate_server_offset_unknown_when_tick_is_stale():
    now = 1_797_000_000.0
    # tick 40 daqiqa eski -> farq 1h20m: chorak soatga yaqin emas -> noaniq
    assert sr.estimate_server_offset(now + 2 * H - 40 * 60, now) is None


# ── Telegram belgisi ─────────────────────────────────────────────────────────
@pytest.mark.parametrize("res,icon", [
    ("WIN", "✅"), ("WIN (TP1)", "✅"), ("WIN (MT5)", "✅"),
    ("LOSS", "❌"), ("LOSS (SL)", "❌"), ("LOSS (MT5)", "❌"),
    ("SKIP", "⏭"), ("PENDING", "⏳"), ("BE (MT5)", "➖"), ("EXPIRED", "•"), (None, "•"),
])
def test_result_icon(res, icon):
    assert sr.result_icon(res) == icon


# ── Haqiqiy holat (foydalanuvchining MT5 jadvali, 2026-12-17) ────────────────
def test_real_eurusd_trade_with_sl_moved_after_news_is_matched_and_lost():
    """eurusd sell 0.018 @1.06744, server vaqti 08:56:53 (XM: UTC+2) = 06:56:53 UTC,
    SL 1.07240 ga siljitilgan va 15:17:00 da shu narxda yopilgan: -8.93 (-0.46%).
    Signal: EUR/USD SELL @1.0678, 06:56 UTC. Asl SL bizga noma'lum — 1.0745 deb olindi.
    """
    import calendar

    srv = lambda h, m, s: calendar.timegm((2026, 12, 17, h, m, s))  # noqa: E731
    deals = [
        deal(1165375208, DEAL_SELL, IN, srv(8, 56, 53), 1.06744, vol=0.018),
        deal(1165375208, DEAL_BUY, OUT, srv(15, 17, 0), 1.07240, vol=0.018, profit=-8.93),
    ]
    (p,) = sr.build_closed_positions(deals)
    sig = signal(ts=calendar.timegm((2026, 12, 17, 6, 56, 0)), entry=1.0678, sl=1.0745)

    # server vaqti aniq (+2h) ham, noma'lum (None) ham — bir xil bitim topiladi
    assert sr.match_signal(sig, [p], claimed=set(), server_offset_sec=2 * H) == p
    assert sr.match_signal(sig, [p], claimed=set(), server_offset_sec=None) == p

    label, r = sr.classify(sig, p)
    assert label == "LOSS (MT5)"
    assert r == pytest.approx(-0.74, abs=0.01)  # 49.6 pip zarar / 67 pip asl risk
