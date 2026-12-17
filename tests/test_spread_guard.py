"""utils/spread_guard.py: spread tekshiruvi (forex pip, kripto/indeks SL ulushi)."""

import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils.spread_guard import (  # noqa: E402
    classify_symbol,
    evaluate_spread,
    parse_limit,
)  # noqa: E402


# ── Instrument turini aniqlash ────────────────────────────────────────────────
@pytest.mark.parametrize(
    "symbol, kind",
    [
        ("EURUSD", "forex"),
        ("EUR/USD", "forex"),
        ("EURUSDm", "forex"),
        ("USDJPY.a", "forex"),
        ("GBPUSD#", "forex"),
        ("AUDJPY", "forex"),
        ("XAUUSD", "metal"),
        ("XAU/USD", "metal"),
        ("GOLD", "metal"),
        ("XAUUSD#", "metal"),
        ("XAGUSD", "metal"),
        ("SILVER", "metal"),
        ("BTCUSD", "crypto"),
        ("BTC/USDT", "crypto"),
        ("BTCUSDT", "crypto"),
        ("ETHUSD", "crypto"),
        ("SOLUSD", "crypto"),
        ("SOL/USDT", "crypto"),
        ("XRPUSD", "crypto"),
        ("AVAX/USD", "crypto"),
        ("US30", "other"),
        ("NAS100", "other"),
        ("USOIL", "other"),
        ("DXY", "other"),
        ("", "other"),
    ],
)
def test_classify_symbol(symbol, kind):
    assert classify_symbol(symbol) == kind


# ── Forex va oltin: eski xulq (pip) saqlanadi ─────────────────────────────────
def test_forex_5_digit_spread_is_measured_in_pips():
    v = evaluate_spread("EURUSD", 5, 0.00001, 12, 1.1, 0.002, max_pips=3.5)
    assert (v.ok, v.kind, v.value, v.limit) == (True, "forex", 1.2, 3.5)


def test_forex_wide_spread_is_blocked_with_the_legacy_message():
    v = evaluate_spread("EURUSD", 5, 0.00001, 60, 1.1, 0.002, max_pips=3.5)
    assert v.ok is False
    assert (
        "Spread juda katta" in v.message
        and "<b>6.0</b> pip (limit: 3.5 pip)" in v.message
    )


def test_jpy_pair_3_digits_uses_the_same_pip_factor():
    assert (
        evaluate_spread("USDJPY", 3, 0.001, 20, 150.0, 0.3, max_pips=3.5).value == 2.0
    )


@pytest.mark.parametrize("symbol", ["XAUUSD", "GOLD", "XAUUSD#", "XAU/USD"])
def test_gold_with_2_digits_counts_10_points_as_1_pip(symbol):
    v = evaluate_spread(symbol, 2, 0.01, 25, 2400.0, 5.0, max_pips=3.5)
    assert (v.ok, v.kind, v.value) == (True, "metal", 2.5)
    assert evaluate_spread(symbol, 2, 0.01, 40, 2400.0, 5.0, max_pips=3.5).ok is False


# ── Kripto va indeks: pip emas, SL masofasining ulushi ────────────────────────
def test_btc_normal_spread_is_not_blocked_by_a_forex_pip_limit():
    """Haqiqiy holat: BTCUSD spread 4000 point = $40, SL masofasi $2704.6."""
    v = evaluate_spread("BTCUSD", 2, 0.01, 4000, 48638.0, 2704.6, max_pips=5.0)
    assert v.ok is True and v.kind == "crypto"
    assert v.spread_price == pytest.approx(40.0)
    assert v.value == pytest.approx(1.48, abs=0.01) and v.limit == 10.0
    assert v.message == ""


def test_btc_spread_that_is_too_big_for_the_stop_is_blocked():
    v = evaluate_spread(
        "BTCUSD", 2, 0.01, 4000, 48638.0, 100.0, max_pips=5.0
    )  # $40 / $100 = 40%
    assert v.ok is False
    assert "$40" in v.message and "40.00%" in v.message and "SL" in v.message
    assert "pip" not in v.message


def test_sl_percent_limit_is_configurable():
    args = ("SOLUSD", 2, 0.01, 50, 150.0, 5.0)  # spread $0.50 = 10% of SL
    assert evaluate_spread(*args, max_pips=5.0, max_sl_pct=10.0).ok is True
    assert evaluate_spread(*args, max_pips=5.0, max_sl_pct=5.0).ok is False


def test_index_uses_the_sl_percent_rule_too():
    v = evaluate_spread(
        "US30", 2, 0.01, 300, 39000.0, 150.0, max_pips=5.0
    )  # $3 / $150 = 2%
    assert (v.ok, v.kind) == (True, "other")


def test_without_a_stop_distance_the_price_percent_fallback_applies():
    ok = evaluate_spread("BTCUSD", 2, 0.01, 4000, 48638.0, None, max_pips=5.0)  # 0.08%
    assert (
        ok.ok is True
        and ok.value == pytest.approx(0.082, abs=0.001)
        and ok.limit == 0.5
    )
    bad = evaluate_spread(
        "BTCUSD", 2, 0.01, 40000, 48638.0, 0.0, max_pips=5.0
    )  # $400 = 0.82%
    assert bad.ok is False and "narx" in bad.message


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(point=0.0, spread_points=4000, price=48638.0),
        dict(point=0.01, spread_points=0, price=48638.0),
        dict(point=0.01, spread_points=None, price=48638.0),
        dict(point=0.01, spread_points=-5, price=48638.0),
    ],
)
def test_unusable_spread_data_never_blocks_trades(kwargs):
    v = evaluate_spread("BTCUSD", 2, sl_distance=2000.0, max_pips=5.0, **kwargs)
    assert v.ok is True


# ── Sozlamani o'qish ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "raw, default, expected",
    [
        ("7.5", 10.0, 7.5),
        (" 3 ", 10.0, 3.0),
        ("3,5", 10.0, 3.5),
        ("abc", 10.0, 10.0),
        ("", 10.0, 10.0),
        (None, 10.0, 10.0),
        ("0", 10.0, 10.0),
        ("-2", 10.0, 10.0),
    ],
)
def test_parse_limit_falls_back_to_the_default_for_bad_values(raw, default, expected):
    assert parse_limit(raw, default) == expected
