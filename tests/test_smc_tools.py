"""SMC vositalari: pivot, struktura (CHoCH), Order Block, Fibonacci, Pullback va Fibo+Engulfing.

Manba: SMC darslik (kirish modeli, order block, fibonacci), Fibo+Engulfing kitobi
(misol 1: fibo0=3182.896, fibo1=3058.349 -> TP1=3024.473, TP2=2981.379).
"""

import pandas as pd
import pytest

from core.smc_tools import (
    atr_value,
    choch_flags,
    confirmed_pivots,
    fib_price,
    fibo_engulfing_setup,
    find_order_block,
    market_structure,
    pivot_flags,
    pullback_setup,
)


def zigzag(points, step=6, wick=0.05):
    """Burilish nuqtalari orasini chiziqli to'ldiradigan sham ketma-ketligi."""
    closes = []
    for a, b in zip(points[:-1], points[1:]):
        closes.extend(a + (b - a) * k / step for k in range(step))
    closes.append(points[-1])
    rows, prev = [], closes[0]
    for c in closes:
        o = (
            prev + c
        ) / 2.0  # ochilish o'rtada: burilish shami yonidagi sham bilan teng high bermaydi
        rows.append((o, max(o, c) + wick, min(o, c) - wick, c))
        prev = c
    return rows


def frame(rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"])


def mirror(df, c=300.0):
    """Narx o'qini teskari aylantiradi: BUY setup -> SELL setup."""
    return pd.DataFrame(
        {
            "open": c - df["open"],
            "high": c - df["low"],
            "low": c - df["high"],
            "close": c - df["close"],
        }
    )


class TestFibPrice:
    def test_book_example_one_levels(self):
        f0, f1 = 3182.896, 3058.349
        assert fib_price(f0, f1, 0.382) == pytest.approx(3135.319, abs=0.01)
        assert fib_price(f0, f1, 0.5) == pytest.approx(3120.62, abs=0.01)
        assert fib_price(f0, f1, 0.786) == pytest.approx(3085.002, abs=0.01)
        assert fib_price(f0, f1, 1.272) == pytest.approx(3024.473, abs=0.01)
        assert fib_price(f0, f1, 1.618) == pytest.approx(2981.379, abs=0.01)

    def test_book_example_two_extension(self):
        assert fib_price(3183.633, 3060.315, 1.272) == pytest.approx(3026.772, abs=0.01)
        assert fib_price(3183.633, 3060.315, 1.618) == pytest.approx(2984.104, abs=0.01)

    def test_upward_direction(self):
        assert fib_price(100.0, 110.0, 1.272) == pytest.approx(112.72)


class TestPivotsAndStructure:
    N = 3

    def test_pivot_flags_match_the_indicator_contract(self):
        df = frame(zigzag([100, 110, 104, 115, 108], step=6))
        ph, pl = pivot_flags(df, self.N)
        highs, lows = confirmed_pivots(df, self.N)
        assert [round(p) for _, p in highs] == [110, 115]
        assert [round(p) for _, p in lows] == [104]
        assert ph.dtype == bool and pl.dtype == bool

    def test_pivot_needs_n_bars_after_it(self):
        df = frame(zigzag([100, 110, 104, 115], step=6))  # 115 ga yetgan oxirgi sham
        highs, _ = confirmed_pivots(df, self.N)
        assert [round(p) for _, p in highs] == [110]  # 115 hali tasdiqlanmagan

    def test_bullish_structure(self):
        df = frame(zigzag([100, 110, 104, 115, 108, 120, 112, 118], step=6))
        assert market_structure(df, self.N) == "bullish"

    def test_bearish_structure(self):
        df = frame(zigzag([120, 110, 116, 105, 112, 100, 108, 103], step=6))
        assert market_structure(df, self.N) == "bearish"

    def test_range_structure(self):
        df = frame(zigzag([100, 110, 104, 112, 102, 113, 101, 106], step=6))
        assert market_structure(df, self.N) == "range"

    def test_too_few_pivots_is_range(self):
        df = frame(zigzag([100, 110, 104], step=6))
        assert market_structure(df, self.N) == "range"

    def _bearish_then_break(self, close):
        rows = zigzag([120, 110, 116, 105, 112, 100, 108, 103], step=6)
        last = rows[-1][3]
        rows.append((last, max(last, close) + 0.05, min(last, close) - 0.05, close))
        return frame(rows)

    def test_choch_up_when_bearish_structure_breaks_up(self):
        out = choch_flags(self._bearish_then_break(113.0), self.N)
        assert out["structure"] == "bearish"
        assert out["choch_up"] is True and out["choch_down"] is False

    def test_no_choch_without_the_break(self):
        out = choch_flags(self._bearish_then_break(107.0), self.N)
        assert out["choch_up"] is False

    def test_break_with_the_trend_is_bos_not_choch(self):
        rows = zigzag([100, 110, 104, 115, 108, 120, 112, 118], step=6)
        last = rows[-1][3]
        rows.append((last, 121.05, last - 0.05, 121.0))  # 120 pivotdan yuqori yopilish
        out = choch_flags(frame(rows), self.N)
        assert out["structure"] == "bullish"
        assert out["choch_up"] is False


class TestOrderBlock:
    def _base(self):
        rows = [(100.0, 100.4, 99.6, 100.1)] * 10
        rows.append((100.4, 100.5, 99.0, 99.2))  # OB: oxirgi ayiq sham (idx 10)
        rows.append((99.3, 103.5, 99.2, 103.2))  # displacement (tana 3.9)
        rows += [(103.2, 103.8, 102.9, 103.5), (103.5, 104.0, 103.2, 103.9)]
        return rows

    def test_bullish_order_block_found(self):
        ob = find_order_block(frame(self._base()), "buy", atr=1.0)
        assert ob is not None
        assert (ob["low"], ob["high"], ob["idx"]) == (99.0, 100.5, 10)
        assert ob["mitigated"] is False

    def test_weak_displacement_gives_no_block(self):
        rows = self._base()
        rows[11] = (99.3, 100.6, 99.2, 100.4)  # tana 1.1 < 1.5 * ATR
        assert find_order_block(frame(rows), "buy", atr=1.0) is None

    def test_block_broken_by_a_close_below_is_invalid(self):
        rows = self._base() + [(103.9, 104.0, 98.0, 98.5)]
        assert find_order_block(frame(rows), "buy", atr=1.0) is None

    def test_block_touched_later_is_mitigated(self):
        rows = self._base() + [
            (103.9, 104.0, 100.2, 103.0),
            (103.0, 103.5, 102.8, 103.4),
        ]
        ob = find_order_block(frame(rows), "buy", atr=1.0)
        assert ob is not None and ob["mitigated"] is True

    def test_sell_side_is_the_mirror(self):
        ob = find_order_block(mirror(frame(self._base())), "sell", atr=1.0)
        assert ob is not None
        assert ob["high"] == pytest.approx(300 - 99.0) and ob["low"] == pytest.approx(
            300 - 100.5
        )

    def test_bad_atr_or_short_frame_is_none(self):
        assert find_order_block(frame(self._base()), "buy", atr=0.0) is None
        assert find_order_block(frame(self._base()[:2]), "buy", atr=1.0) is None
        assert find_order_block(frame(self._base()), "buy", atr=float("nan")) is None


def pullback_frame(final_rows=None):
    """100 -> 112 (PH1) -> 104 (L) -> 120 (BOS, HH), so'ng 0.64 gacha pulback + yutuvchi sham."""
    rows = zigzag([100, 112, 104, 120], step=6)
    last = rows[-1][3]
    for k in range(1, 7):  # 120 dan ~109.5 gacha tushish
        c = 120.0 - k * 1.75
        rows.append((last, last + 0.05, c - 0.05, c))
        last = c
    rows += final_rows or [
        (109.5, 109.6, 108.8, 108.9),  # ayiq sham
        (108.8, 109.8, 108.7, 109.7),  # yutuvchi (ko'tarilgan) sham
    ]
    return frame(rows)


class TestPullbackSetup:
    ATR = 2.0

    def test_buy_pullback_into_discount_with_engulfing(self):
        s = pullback_setup(pullback_frame(), self.ATR, n=3)
        assert s is not None
        assert s["direction"] == "buy"
        assert 104 - 0.5 < s["sl"] < 104  # swing past + ATR bufer
        assert s["tp1"] == pytest.approx(104 + 1.272 * 16, abs=0.3)
        assert s["tp2"] == pytest.approx(104 + 1.618 * 16, abs=0.3)
        assert s["tp3"] == pytest.approx(104 + 2.0 * 16, abs=0.3)
        assert 0.5 <= s["retrace"] <= 0.786
        assert "Bullish Engulfing" in s["patterns"]
        assert s["rr"] >= 1.5

    def test_sell_pullback_is_the_mirror_image(self):
        buy = pullback_setup(pullback_frame(), self.ATR, n=3)
        sell = pullback_setup(mirror(pullback_frame()), self.ATR, n=3)
        assert sell is not None and sell["direction"] == "sell"
        assert sell["sl"] == pytest.approx(300 - buy["sl"], abs=1e-6)
        assert sell["tp2"] == pytest.approx(300 - buy["tp2"], abs=1e-6)
        assert "Bearish Engulfing" in sell["patterns"]

    def test_custom_targets(self):
        s = pullback_setup(pullback_frame(), self.ATR, n=3, targets=(1.0, 1.272, 1.618))
        assert s["tp1"] == pytest.approx(120.05, abs=0.1)  # oldingi swing high
        assert s["tp2"] == pytest.approx(104 + 1.272 * 16, abs=0.3)

    def test_price_not_pulled_back_enough_gives_nothing(self):
        rows = zigzag([100, 112, 104, 120], step=6)
        last = rows[-1][3]
        rows.append((last, last + 0.05, 118.0, 118.2))
        rows.append((118.1, 119.0, 118.0, 118.9))
        assert pullback_setup(frame(rows), self.ATR, n=3) is None

    def test_invalid_when_the_leg_start_was_broken(self):
        df = pullback_frame(
            [(109.5, 109.6, 103.0, 109.0), (108.8, 109.8, 108.7, 109.7)]
        )
        assert pullback_setup(df, self.ATR, n=3) is None

    def test_without_confirmation_candle_nothing_unless_disabled(self):
        df = pullback_frame(
            [(109.5, 109.6, 108.9, 109.0), (109.0, 109.5, 108.8, 109.2)]
        )
        assert pullback_setup(df, self.ATR, n=3) is None
        relaxed = pullback_setup(df, self.ATR, n=3, require_pattern=False)
        assert relaxed is not None and relaxed["patterns"] == []

    def test_old_displacement_is_ignored(self):
        assert pullback_setup(pullback_frame(), self.ATR, n=3, max_age=3) is None

    def test_no_bos_no_setup(self):
        # 100 -> 112 -> 104 -> 111 (112 dan pastda qoladi: BOS yo'q)
        rows = zigzag([100, 112, 104, 111], step=6)
        last = rows[-1][3]
        for k in range(1, 5):
            c = 111.0 - k * 1.1
            rows.append((last, last + 0.05, c - 0.05, c))
            last = c
        rows += [(106.8, 106.9, 106.2, 106.3), (106.2, 107.5, 106.1, 107.4)]
        assert pullback_setup(frame(rows), self.ATR, n=3, min_rr=0.0) is None

    def test_min_rr_filters_poor_setups(self):
        assert pullback_setup(pullback_frame(), self.ATR, n=3, min_rr=50.0) is None

    def test_doji_last_candle_is_indecision_even_without_pattern_requirement(self):
        df = pullback_frame(
            [(109.5, 109.6, 108.9, 109.0), (109.0, 110.0, 108.0, 109.02)]
        )
        assert pullback_setup(df, self.ATR, n=3, require_pattern=False) is None

    def test_short_frame_is_none(self):
        assert pullback_setup(pullback_frame().head(10), self.ATR, n=3) is None


def fibo_engulf_frame(close_last=3120.62, extra_after=None):
    """Kitobdagi 1-misol: fibo0=3182.896 (swing high), fibo1=3058.349 (yutuvchi sham pasti)."""
    rows = []
    price = 3100.0
    for _ in range(20):  # ko'tarilish
        rows.append((price, price + 4.0, price - 1.0, price + 3.5))
        price += 3.5
    rows.append((3175.0, 3182.0, 3168.0, 3180.0))  # oxirgi yashil sham (high 3182.0)
    rows.append((3182.896, 3182.896, 3058.349, 3060.0))  # yutuvchi ayiq sham
    rows += extra_after or [
        (3062.0, 3075.0, 3058.5, 3073.0),
        (3073.0, 3095.0, 3070.0, 3092.0),
        (3092.0, 3125.0, 3090.0, 3121.0),
        (3118.0, 3122.0, 3117.0, close_last),
    ]
    return frame(rows)


class TestFiboEngulfing:
    ATR = 2.0

    def test_book_example_one_sell(self):
        s = fibo_engulfing_setup(fibo_engulf_frame(), self.ATR, min_rr=1.0)
        assert s is not None
        assert s["direction"] == "sell"
        assert s["fibo0"] == pytest.approx(3182.896)
        assert s["fibo1"] == pytest.approx(3058.349)
        assert s["tp1"] == pytest.approx(3024.473, abs=0.01)
        assert s["tp2"] == pytest.approx(2981.379, abs=0.01)
        assert 3182.896 <= s["sl"] <= 3183.5  # fibo 0 + kichik bufer
        assert 0.382 <= s["level"] <= 0.786
        assert "Bearish Engulfing" in s["patterns"]

    def test_buy_side_is_the_mirror(self):
        sell = fibo_engulfing_setup(fibo_engulf_frame(), self.ATR, min_rr=1.0)
        buy = fibo_engulfing_setup(
            mirror(fibo_engulf_frame(), 6000.0), self.ATR, min_rr=1.0
        )
        assert buy is not None and buy["direction"] == "buy"
        assert buy["tp1"] == pytest.approx(6000.0 - sell["tp1"], abs=1e-6)
        assert buy["tp2"] == pytest.approx(6000.0 - sell["tp2"], abs=1e-6)

    def test_price_outside_entry_zone_gives_nothing(self):
        df = fibo_engulf_frame(
            extra_after=[
                (3062.0, 3075.0, 3058.5, 3073.0),
                (3073.0, 3080.0, 3070.0, 3075.0),
            ]
        )
        assert (
            fibo_engulfing_setup(df, self.ATR, min_rr=1.0) is None
        )  # 0.786 dan pastda

    def test_price_beyond_fibo0_cancels_the_setup(self):
        df = fibo_engulf_frame(
            extra_after=[
                (3062.0, 3190.0, 3058.5, 3125.0),
                (3125.0, 3126.0, 3118.0, 3120.0),
            ]
        )
        assert fibo_engulfing_setup(df, self.ATR, min_rr=1.0) is None

    def test_price_that_already_broke_fibo1_cancels_the_setup(self):
        df = fibo_engulf_frame(
            extra_after=[
                (3062.0, 3070.0, 3040.0, 3050.0),
                (3050.0, 3125.0, 3049.0, 3121.0),
            ]
        )
        assert fibo_engulfing_setup(df, self.ATR, min_rr=1.0) is None

    def test_rr_gate(self):
        assert fibo_engulfing_setup(fibo_engulf_frame(), self.ATR, min_rr=5.0) is None

    def test_old_engulfing_is_ignored(self):
        assert (
            fibo_engulfing_setup(fibo_engulf_frame(), self.ATR, min_rr=1.0, max_age=2)
            is None
        )

    def test_no_engulfing_no_setup(self):
        rows = [(100.0 + i, 101.0 + i, 99.5 + i, 100.8 + i) for i in range(30)]
        assert fibo_engulfing_setup(frame(rows), self.ATR, min_rr=1.0) is None

    def test_loose_engulfing_accepted_only_when_full_is_off(self):
        rows = list(fibo_engulf_frame().itertuples(index=False, name=None))
        # yutuvchi shamning ochilishi oldingi high (3182.0) dan past: faqat tana qamraydi
        rows[21] = (3181.0, 3182.896, 3058.349, 3060.0)
        df = frame(rows)
        assert fibo_engulfing_setup(df, self.ATR, min_rr=1.0, full=True) is None
        assert fibo_engulfing_setup(df, self.ATR, min_rr=1.0, full=False) is not None


class TestAtr:
    def test_atr_of_constant_range(self):
        df = frame([(100, 101, 99, 100)] * 30)
        assert atr_value(df) == pytest.approx(2.0)

    def test_short_frame_gives_zero(self):
        assert atr_value(frame([(100, 101, 99, 100)] * 5)) == 0.0
