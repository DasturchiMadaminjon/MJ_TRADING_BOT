"""Pivot (fraktal) aniqlash: kechikish, qayta chizilmaslik va pivot yo'q holati.

Shartnoma (core/indicator.py): ph[i] == True  <=>  (i - n)-sham pivot, va u
i-shamda (n ta sham o'tgach) tasdiqlanadi. Hech qachon kelajak shamga qaralmaydi.
"""

import numpy as np
import pandas as pd
import pytest

from core.indicator import GeminiIndicator

N = 5


def _frame(highs, lows=None):
    highs = np.asarray(highs, dtype=float)
    lows = highs - 1.0 if lows is None else np.asarray(lows, dtype=float)
    close = (highs + lows) / 2.0
    return pd.DataFrame(
        {"open": close, "high": highs, "low": lows, "close": close, "volume": 1.0},
        index=pd.date_range("2026-01-01", periods=len(highs), freq="1h"),
    )


def _falling_with_peak(n_bars, peak_at, peak=110.0):
    """Qat'iy pasayuvchi high lar; faqat peak_at da yagona pivot high."""
    highs = 100.0 - 0.1 * np.arange(n_bars)
    highs[peak_at] = peak
    return highs


@pytest.fixture
def ind():
    return GeminiIndicator({"smc": {"swing_len": N}, "tp": {}})


class TestPivotTiming:
    def test_pivot_confirmed_exactly_n_bars_after_extreme(self, ind):
        df = _frame(_falling_with_peak(56, peak_at=50))  # oxirgi sham = 55
        ph, _ = ind._get_swings(df, N)
        assert bool(ph.iloc[55]), "50-sham pivoti 55-shamda tasdiqlanishi kerak"

    def test_pivot_not_flagged_before_confirmation(self, ind):
        df = _frame(_falling_with_peak(55, peak_at=50))  # oxirgi sham = 54
        ph, _ = ind._get_swings(df, N)
        assert not ph.any()

    def test_pivot_low_confirmed_exactly_n_bars_after_extreme(self, ind):
        lows = 100.0 + 0.1 * np.arange(56)  # qat'iy o'suvchi: pivot low yo'q
        lows[50] = 90.0
        df = _frame(lows + 1.0, lows)
        _, pl = ind._get_swings(df, N)
        assert bool(pl.iloc[55])


class TestNoLookAheadNoRepaint:
    @pytest.mark.parametrize("cut", [57, 60, 70])
    def test_prefix_result_equals_full_result(self, ind, cut):
        rng = np.random.default_rng(7)
        highs = 100 + np.cumsum(rng.normal(0, 0.4, 90))
        full = _frame(highs)
        ph_full, pl_full = ind._get_swings(full, N)
        ph_cut, pl_cut = ind._get_swings(full.iloc[:cut], N)
        assert ph_cut.equals(
            ph_full.iloc[:cut]
        ), "yangi shamlar eski pivotlarni o'zgartirmasligi kerak"
        assert pl_cut.equals(pl_full.iloc[:cut])


class TestStructureBreak:
    def test_below_confirmed_pivot_is_not_bos(self, ind):
        highs = _falling_with_peak(48, peak_at=40)
        highs[47] = 109.0  # pivot (110) dan past
        res = ind._detect_structure_break(_frame(highs), N)
        assert res["bos_up"] is False
        assert res["sweep_up"] is False

    def test_close_above_confirmed_pivot_is_bos(self, ind):
        highs = _falling_with_peak(48, peak_at=40)
        highs[47] = 112.0
        df = _frame(highs)
        df.loc[df.index[47], "close"] = 111.5
        res = ind._detect_structure_break(df, N)
        assert res["bos_up"] is True

    def test_older_pivot_break_below_latest_pivot_is_not_bos(self, ind):
        """Eng yangi pivot (110) buzilmasa, eski pivot (105) ustidagi sham BOS emas."""
        highs = 100.0 - 0.1 * np.arange(47)
        highs[30] = 105.0
        highs[41] = 110.0  # 46-shamda tasdiqlanadi (oxirgi sham)
        highs[46] = 106.0
        df = _frame(highs)
        df.loc[df.index[46], "close"] = 105.8
        res = ind._detect_structure_break(df, N)
        assert res["bos_up"] is False

    def test_wick_above_pivot_with_close_below_is_sweep(self, ind):
        highs = _falling_with_peak(48, peak_at=40)
        highs[47] = 112.0
        df = _frame(highs)
        df.loc[df.index[47], "close"] = 100.0
        res = ind._detect_structure_break(df, N)
        assert res["sweep_up"] is True
        assert res["bos_up"] is False

    def test_no_pivot_at_all_gives_no_break(self, ind):
        highs = 100.0 - 0.1 * np.arange(48)  # pivot yo'q
        res = ind._detect_structure_break(_frame(highs), N)
        assert res == {
            "bos_up": False,
            "bos_down": False,
            "sweep_up": False,
            "sweep_down": False,
        }

    def test_no_pivot_low_gives_no_bearish_break(self, ind):
        lows = 100.0 + 0.1 * np.arange(48)  # pivot low yo'q
        df = _frame(lows + 1.0, lows)
        df.loc[df.index[47], "low"] = 50.0
        res = ind._detect_structure_break(df, N)
        assert res["bos_down"] is False and res["sweep_down"] is False
