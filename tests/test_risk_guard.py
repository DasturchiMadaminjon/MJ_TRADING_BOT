"""utils/risk_guard: kunlik zarar byudjeti va umumiy ochiq risk (sof funksiyalar).

MetaTrader5 kerak emas. Raqamlar EURUSD uchun: tick 0.00001, 1 lot 1 tick = $1,
ya'ni 20 pip (0.0020) SL da 1 lot = $200, 0.01 lot = $2.
"""

import pytest

from utils import risk_guard as rg

TICK, TVAL = 0.00001, 1.0


def pos(side="BUY", volume=0.1, entry=1.1000, sl=1.0980, ts=TICK, tv=TVAL):
    return {
        "side": side,
        "volume": volume,
        "entry": entry,
        "sl": sl,
        "tick_size": ts,
        "tick_value": tv,
    }


# ── parse_pct ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("3", 3.0),
        ("2,5", 2.5),
        (" 6.0 ", 6.0),
        ("0", 0.0),
        (4, 4.0),
        ("", 5.0),
        (None, 5.0),
        ("abc", 5.0),
        ("-1", 5.0),
        ("nan", 5.0),
        ("inf", 5.0),
    ],
)
def test_parse_pct_falls_back_to_default_on_garbage(raw, expected):
    assert rg.parse_pct(raw, 5.0) == pytest.approx(expected)


# ── position_risk_usd ────────────────────────────────────────────────────────
def test_position_risk_buy():
    p = pos("BUY", 0.1, 1.1000, 1.0980)
    assert rg.position_risk_usd(**p) == pytest.approx(20.0)


def test_position_risk_sell():
    p = pos("SELL", 0.1, 1.1000, 1.1020)
    assert rg.position_risk_usd(**p) == pytest.approx(20.0)


def test_position_risk_zero_when_sl_locked_in_profit_buy():
    p = pos("BUY", 0.5, 1.1000, 1.1005)  # SL kirishdan yuqorida (breakeven+)
    assert rg.position_risk_usd(**p) == 0.0


def test_position_risk_zero_when_sl_locked_in_profit_sell():
    p = pos("SELL", 0.5, 1.1000, 1.0995)
    assert rg.position_risk_usd(**p) == 0.0


def test_position_risk_unknown_without_sl():
    assert rg.position_risk_usd(**pos(sl=0.0)) is None


def test_position_risk_unknown_without_tick_data():
    assert rg.position_risk_usd(**pos(ts=0.0)) is None
    assert rg.position_risk_usd(**pos(tv=0.0)) is None


# ── open_risk_total ──────────────────────────────────────────────────────────
def test_open_risk_total_sums_known_positions():
    items = [pos(volume=0.1), pos("SELL", 0.05, 1.1, 1.102)]
    assert rg.open_risk_total(items, unknown_usd=3.0) == pytest.approx(30.0)


def test_open_risk_total_counts_unknown_at_fallback():
    items = [pos(sl=0.0), pos(ts=0.0), pos(volume=0.01)]
    assert rg.open_risk_total(items, unknown_usd=3.0) == pytest.approx(3.0 + 3.0 + 2.0)


def test_open_risk_total_empty_is_zero():
    assert rg.open_risk_total([], unknown_usd=3.0) == 0.0


# ── total_risk_check ─────────────────────────────────────────────────────────
def test_total_risk_exactly_at_limit_is_allowed():
    ok, pct, _ = rg.total_risk_check(
        open_usd=4.0, new_usd=2.0, equity=100.0, max_pct=6.0
    )
    assert ok and pct == pytest.approx(6.0)


def test_total_risk_over_limit_is_blocked_with_numbers():
    ok, pct, msg = rg.total_risk_check(4.5, 2.0, 100.0, 6.0)
    assert not ok
    assert pct == pytest.approx(6.5)
    assert "ochiq risk" in msg and "6.5" in msg and "6.0" in msg


def test_total_risk_zero_limit_means_off():
    ok, _, _ = rg.total_risk_check(500.0, 500.0, 100.0, 0.0)
    assert ok


def test_total_risk_non_positive_equity_is_blocked():
    ok, _, msg = rg.total_risk_check(0.0, 1.0, 0.0, 6.0)
    assert not ok and "Kapital" in msg


# ── day_budget_check ─────────────────────────────────────────────────────────
def test_day_budget_exactly_remaining_is_allowed():
    ok, remaining, _ = rg.day_budget_check(
        day_pnl_usd=-1.0, base=100.0, limit_pct=3.0, new_risk_usd=2.0
    )
    assert ok and remaining == pytest.approx(2.0)


def test_day_budget_over_remaining_is_blocked():
    ok, remaining, msg = rg.day_budget_check(-1.0, 100.0, 3.0, 2.01)
    assert not ok
    assert remaining == pytest.approx(2.0)
    assert "byudjet" in msg and "$2.01" in msg and "$2.00" in msg


def test_day_budget_profit_does_not_increase_budget_beyond_limit():
    ok, remaining, _ = rg.day_budget_check(+5.0, 100.0, 3.0, 3.0)
    assert ok and remaining == pytest.approx(3.0)
    ok2, _, _ = rg.day_budget_check(+5.0, 100.0, 3.0, 3.01)
    assert not ok2


def test_day_budget_already_exhausted_is_blocked():
    ok, remaining, _ = rg.day_budget_check(-4.0, 100.0, 3.0, 0.5)
    assert not ok and remaining == 0.0


def test_day_budget_zero_limit_means_off():
    ok, _, _ = rg.day_budget_check(-99.0, 100.0, 0.0, 50.0)
    assert ok


def test_day_budget_non_positive_base_is_blocked():
    ok, _, msg = rg.day_budget_check(0.0, 0.0, 3.0, 1.0)
    assert not ok and "baza" in msg.lower()
