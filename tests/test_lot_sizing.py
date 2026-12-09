"""utils/lot_sizing.py uchun testlar: lot hech qachon riskdan oshmasligi kerak."""

import pytest

from utils import lot_sizing as ls

# EURUSD: 1 lot da 1 tick (0.00001) = 1$, ya'ni 20 pip SL = 200 tick = 200$/lot
EUR = dict(
    sl_distance=0.0020,
    tick_size=0.00001,
    tick_value=1.0,
    vol_min=0.01,
    vol_max=100.0,
    vol_step=0.01,
)


# ── floor_to_step ────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "value, step, expected",
    [
        (0.0149, 0.01, 0.01),
        (0.0199, 0.01, 0.01),
        (0.07, 0.01, 0.07),
        (0.0596, 0.01, 0.05),
        (0.05999999999999, 0.01, 0.06),
        (0.0079, 0.001, 0.007),
        (0.26, 0.1, 0.2),
    ],
)
def test_floor_to_step_never_rounds_up(value, step, expected):
    assert ls.floor_to_step(value, step) == pytest.approx(expected)


def test_floor_to_step_rejects_bad_step():
    with pytest.raises(ValueError):
        ls.floor_to_step(0.1, 0)


# ── lot_for_risk ─────────────────────────────────────────────────────────────
def test_lot_scales_with_deposit():
    lot_600, _ = ls.lot_for_risk(600.0, 2.0, **EUR)
    lot_1200, _ = ls.lot_for_risk(1200.0, 2.0, **EUR)
    assert lot_600 == pytest.approx(0.06)
    assert lot_1200 == pytest.approx(0.12)


def test_lot_is_floored_not_rounded_up():
    # 5% * 70 = 3.5$ -> 3.5/200 = 0.0175 lot -> 0.01 (0.02 emas)
    lot, _ = ls.lot_for_risk(70.0, 5.0, **EUR)
    assert lot == pytest.approx(0.01)


def test_below_min_lot_means_no_trade_not_min_lot():
    # 1% * 70 = 0.7$ -> 0.0035 lot < 0.01: bitim ochilmasligi kerak
    lot, why = ls.lot_for_risk(70.0, 1.0, **EUR)
    assert lot is None
    assert "minimal lot" in why


def test_vol_max_caps_lot():
    lot, _ = ls.lot_for_risk(10_000_000.0, 2.0, **{**EUR, "vol_max": 5.0})
    assert lot == pytest.approx(5.0)


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(equity=0.0, risk_pct=2.0),
        dict(equity=-5.0, risk_pct=2.0),
        dict(equity=100.0, risk_pct=0.0),
        dict(equity=100.0, risk_pct=2.0, sl_distance=0.0),
        dict(equity=100.0, risk_pct=2.0, tick_size=0.0),
        dict(equity=100.0, risk_pct=2.0, tick_value=0.0),
    ],
)
def test_invalid_inputs_return_none(kwargs):
    params = {**EUR, **kwargs}
    lot, why = ls.lot_for_risk(
        params.pop("equity"),
        params.pop("risk_pct"),
        **params,
    )
    assert lot is None and why


# ── risk_check ───────────────────────────────────────────────────────────────
def test_risk_check_blocks_copied_lot_on_small_account():
    # 0.06 lot * 200$ = 12$; 70$ hisobda bu 17.1%
    ok, usd, pct, why = ls.risk_check(
        0.06,
        70.0,
        EUR["sl_distance"],
        EUR["tick_size"],
        EUR["tick_value"],
        max_risk_pct=3.0,
    )
    assert not ok
    assert usd == pytest.approx(12.0)
    assert pct == pytest.approx(17.14, abs=0.01)
    assert why


def test_risk_check_allows_min_lot_when_within_cap():
    ok, usd, pct, _ = ls.risk_check(
        0.01,
        70.0,
        EUR["sl_distance"],
        EUR["tick_size"],
        EUR["tick_value"],
        max_risk_pct=3.0,
    )
    assert ok
    assert usd == pytest.approx(2.0)
    assert pct == pytest.approx(2.857, abs=0.001)


@pytest.mark.parametrize("sl_distance", [0.0, -1.0])
def test_risk_check_refuses_trade_without_valid_sl(sl_distance):
    ok, _, _, why = ls.risk_check(0.01, 70.0, sl_distance, 0.00001, 1.0, 3.0)
    assert not ok and "SL" in why


def test_risk_check_refuses_when_equity_is_zero():
    ok, _, _, _ = ls.risk_check(0.01, 0.0, 0.002, 0.00001, 1.0, 3.0)
    assert not ok
