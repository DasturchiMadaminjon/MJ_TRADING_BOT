"""utils/position_sizer.py: hajm rejalashtirilgan riskdan oshmasligi kerak."""

import os
import random
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils.position_sizer import (  # noqa: E402
    INSTRUMENT_SPECS,
    calculate_position,
    format_position_line,
    pip_value_per_lot,
)  # noqa: E402


def test_btc_lot_is_floored_to_the_step_not_raised_to_the_minimum():
    """Signaldagi holat: $612.24 * 2% = $12.24, SL $2705 -> 0.004 BTC (xavf $10.82)."""
    d = calculate_position(612.24, 2.0, 48638, 51343, "BTC/USDT")
    assert d["risk_dollar"] == 12.24
    assert d["lot_size"] == 0.004
    assert d["lot_size"] * 2705 <= 12.24
    assert d["below_min"] is False


def test_btc_below_minimum_is_reported_instead_of_showing_a_bigger_lot():
    d = calculate_position(
        100.0, 2.0, 48638, 51343, "BTC/USDT"
    )  # $2 risk, 0.001 BTC = $2.7
    assert d["lot_size"] == 0.0 and d["below_min"] is True
    assert d["risk_at_min"] == pytest.approx(2.705)


def test_forex_lot_is_rounded_down_never_up():
    d = calculate_position(1000.0, 2.0, 1.0500, 1.0477, "EUR/USD")  # 23 pip, $20
    assert d["lot_size"] == 0.08  # 0.0869 -> 0.08 (eski kod 0.09 berardi: xavf $20.7)


def test_forex_exact_division_is_not_hurt_by_float_noise():
    d = calculate_position(
        1000.0, 2.0, 1.0500, 1.0480, "EUR/USD"
    )  # 20 pip, $20 -> 0.10
    assert d["lot_size"] == 0.1


def test_small_forex_account_gets_a_below_minimum_flag():
    d = calculate_position(
        78.0, 2.0, 1.0500, 1.0480, "EUR/USD"
    )  # $1.56 / (20 pip * $10) = 0.0078
    assert d["lot_size"] == 0.0 and d["below_min"] is True
    assert d["risk_at_min"] == pytest.approx(2.0)  # 0.01 lot * 20 pip * $10


def test_gold_lot():
    d = calculate_position(612.0, 2.0, 2400.0, 2395.0, "XAU/USD")  # 500 pip, $12.24
    assert d["lot_size"] == 0.02


def test_zero_stop_distance_keeps_the_old_shape():
    d = calculate_position(1000.0, 2.0, 1.05, 1.05, "EUR/USD")
    assert d["lot_size"] == 0.0 and d["sl_pips"] == 0


def test_risk_is_never_exceeded_for_any_supported_symbol():
    rnd = random.Random(7)
    for _ in range(400):
        sym = rnd.choice(list(INSTRUMENT_SPECS))
        spec = INSTRUMENT_SPECS[sym]
        entry = rnd.uniform(0.5, 60000)
        dist = entry * rnd.uniform(0.0005, 0.08)
        sl = entry - dist if rnd.random() < 0.5 else entry + dist
        d = calculate_position(
            rnd.uniform(50, 20000), rnd.choice([0.5, 1, 2, 3]), entry, sl, sym
        )
        if d["lot_size"] > 0:
            used = (
                d["lot_size"]
                * (abs(entry - sl) / spec["pip_size"])
                * pip_value_per_lot(spec, entry)
            )
            assert used <= d["risk_dollar"] + 1e-6, (sym, d)
            assert d["lot_size"] >= spec["min_lot"] - 1e-12
        else:
            assert d.get("below_min") or d["sl_pips"] == 0


def test_line_shows_the_floored_btc_size():
    line = format_position_line(612.24, 2.0, 48638, 51343, 44581, 41877, "BTC/USDT")
    assert "0.004 BTC" in line and "0.001 BTC" not in line
    assert "Position Sizing" in line and "R:R" in line


def test_line_explains_a_below_minimum_case():
    line = format_position_line(100.0, 2.0, 48638, 51343, 44581, 41877, "BTC/USDT")
    assert (
        "Position Sizing" in line
        and "minimal 0.001 BTC" in line
        and "sig'maydi" in line
    )
    assert "R:R" in line


def test_line_for_zero_distance_stays_a_plain_risk_line():
    assert (
        format_position_line(1000.0, 2.0, 1.05, 1.05, 1.06, 1.07, "EUR/USD")
        == "💰 Risk: $20 (2.0%)"
    )
