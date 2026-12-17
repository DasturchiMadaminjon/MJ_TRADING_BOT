"""Sham shakllari (Simple Trading Book + Fibo/Engulfing kitobi).

Yutuvchi sham: ikkinchi tana birinchisini qamraydi (qat'iy variant: soyalarni ham).
Bolg'a / otuvchi yulduz, tong / oqshom yulduzi, uch askar / uch qarg'a, doji.
"""

import pandas as pd

from core.patterns import (
    detect_patterns,
    is_bearish_engulfing,
    is_bullish_engulfing,
    is_doji,
    is_evening_star,
    is_hammer,
    is_morning_star,
    is_shooting_star,
    is_three_crows,
    is_three_soldiers,
)


def frame(rows):
    """rows: (open, high, low, close)."""
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"])


class TestEngulfing:
    def test_bullish_body_engulfing(self):
        df = frame([(10.0, 10.2, 8.8, 9.0), (8.9, 10.3, 8.8, 10.1)])
        assert is_bullish_engulfing(df) is True
        assert is_bearish_engulfing(df) is False

    def test_bearish_body_engulfing(self):
        df = frame([(9.0, 10.2, 8.8, 10.0), (10.1, 10.3, 8.7, 8.9)])
        assert is_bearish_engulfing(df) is True
        assert is_bullish_engulfing(df) is False

    def test_body_inside_previous_is_not_engulfing(self):
        df = frame([(10.0, 10.5, 8.5, 9.0), (9.2, 9.9, 9.1, 9.8)])
        assert is_bullish_engulfing(df) is False

    def test_same_colour_is_not_engulfing(self):
        df = frame([(9.0, 10.2, 8.8, 10.0), (8.9, 10.9, 8.8, 10.8)])
        assert is_bullish_engulfing(df) is False

    def test_strict_mode_requires_shadows_to_be_engulfed_too(self):
        # tana qamraydi, lekin oldingi shamning soyasi (10.6) tashqarida qoladi
        df = frame([(10.0, 10.6, 8.8, 9.0), (8.9, 10.3, 8.8, 10.1)])
        assert is_bullish_engulfing(df) is True
        assert is_bullish_engulfing(df, full=True) is False
        full = frame([(10.0, 10.2, 8.8, 9.0), (8.7, 10.4, 8.6, 10.3)])
        assert is_bullish_engulfing(full, full=True) is True

    def test_needs_two_candles_and_no_crash_on_flat(self):
        assert is_bullish_engulfing(frame([(1, 1, 1, 1)])) is False
        assert is_bullish_engulfing(frame([(1, 1, 1, 1), (1, 1, 1, 1)])) is False

    def test_index_argument_looks_at_an_earlier_pair(self):
        df = frame(
            [(10.0, 10.2, 8.8, 9.0), (8.9, 10.3, 8.8, 10.1), (10.1, 10.2, 10.0, 10.1)]
        )
        assert is_bullish_engulfing(df, idx=-2) is True
        assert is_bullish_engulfing(df) is False


class TestPinBars:
    def test_hammer(self):
        assert is_hammer(frame([(10.0, 10.1, 8.0, 10.05)])) is True

    def test_hammer_needs_long_lower_wick(self):
        assert is_hammer(frame([(10.0, 10.5, 9.5, 10.3)])) is False

    def test_shooting_star(self):
        assert is_shooting_star(frame([(10.0, 12.0, 9.95, 10.05)])) is True
        assert is_hammer(frame([(10.0, 12.0, 9.95, 10.05)])) is False

    def test_zero_range_candle_is_neither(self):
        df = frame([(5, 5, 5, 5)])
        assert not is_hammer(df) and not is_shooting_star(df)


class TestStars:
    def test_morning_star(self):
        df = frame(
            [(12.0, 12.1, 9.9, 10.0), (9.8, 9.9, 9.5, 9.7), (9.8, 11.8, 9.7, 11.7)]
        )
        assert is_morning_star(df) is True
        assert is_evening_star(df) is False

    def test_evening_star(self):
        df = frame(
            [
                (10.0, 12.1, 9.9, 12.0),
                (12.2, 12.5, 12.1, 12.3),
                (12.2, 12.3, 10.2, 10.3),
            ]
        )
        assert is_evening_star(df) is True
        assert is_morning_star(df) is False

    def test_third_candle_must_close_beyond_first_midpoint(self):
        df = frame(
            [(12.0, 12.1, 9.9, 10.0), (9.8, 9.9, 9.5, 9.7), (9.8, 10.6, 9.7, 10.5)]
        )
        assert is_morning_star(df) is False

    def test_needs_three_candles(self):
        assert is_morning_star(frame([(1, 2, 0, 1), (1, 2, 0, 1)])) is False


class TestSoldiersCrows:
    def test_three_white_soldiers(self):
        df = frame(
            [
                (10.0, 10.6, 9.9, 10.5),
                (10.3, 11.1, 10.2, 11.0),
                (10.8, 11.7, 10.7, 11.6),
            ]
        )
        assert is_three_soldiers(df) is True
        assert is_three_crows(df) is False

    def test_three_black_crows(self):
        df = frame(
            [(11.6, 11.7, 10.8, 10.9), (11.0, 11.1, 10.2, 10.3), (10.5, 10.6, 9.7, 9.8)]
        )
        assert is_three_crows(df) is True
        assert is_three_soldiers(df) is False

    def test_not_higher_closes_is_not_soldiers(self):
        df = frame(
            [
                (10.0, 10.6, 9.9, 10.5),
                (10.3, 10.9, 10.2, 10.4),
                (10.8, 11.7, 10.7, 11.6),
            ]
        )
        assert is_three_soldiers(df) is False


class TestDojiAndDetect:
    def test_doji(self):
        assert is_doji(frame([(10.0, 11.0, 9.0, 10.05)])) is True
        assert is_doji(frame([(10.0, 11.0, 9.0, 10.8)])) is False

    def test_detect_patterns_groups_by_bias(self):
        df = frame([(10.0, 10.2, 8.8, 9.0), (8.9, 10.3, 8.8, 10.1)])
        found = detect_patterns(df)
        assert "Bullish Engulfing" in found["bullish"]
        assert found["bearish"] == []
        assert found["indecision"] is False

    def test_detect_patterns_flags_indecision(self):
        df = frame([(10.0, 10.5, 9.5, 10.0), (10.0, 11.0, 9.0, 10.02)])
        assert detect_patterns(df)["indecision"] is True

    def test_detect_patterns_on_short_frame_is_empty(self):
        out = detect_patterns(frame([(1, 2, 0, 1)]))
        assert out["bullish"] == [] and out["bearish"] == []
