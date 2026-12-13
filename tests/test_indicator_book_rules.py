"""core/indicator.py: kitob talablari (T2, T3, T4, T7, T16, T17, T18) va mavjud BOS xatti-harakati.

generate_signal() avval hech qachon haqiqiy mantiq bilan test qilinmagan edi, shuning uchun
birinchi guruh (TestBosCharacterization) hozirgi xatti-harakatni qotiradi.
"""

import pytest

from core.indicator import GeminiIndicator
from tests.test_smc_tools import fibo_engulf_frame, frame, pullback_frame, zigzag


def padded(rows, price, total=130):
    """Boshiga yassi shamlar qo'shadi (indikator 100 shamli oyna talab qiladi)."""
    pad = [(price, price + 0.2, price - 0.2, price)] * max(0, total - len(rows))
    return frame(pad + list(rows))


def bos_buy_rows():
    rows = zigzag([100, 110, 104, 115, 108, 114, 109, 113], step=8)
    rows.append(
        (113.0, 116.6, 112.9, 116.5)
    )  # oxirgi pivot high (114.05) dan yuqori yopilish
    return rows


def trending_df(start, end, n=260):
    step = (end - start) / (n - 1)
    rows = []
    for i in range(n):
        c = start + step * i
        rows.append((c - step / 2, c + 0.2, c - 0.2, c))
    return frame(rows)


def make(cfg_smc=None, tp=None):
    smc = {"min_quality": 40.0}
    smc.update(cfg_smc or {})
    return GeminiIndicator({"smc": smc, "tp": tp or {}})


class TestBosCharacterization:
    def test_bos_up_gives_a_buy_with_default_multipliers(self):
        sig = make().generate_signal(padded(bos_buy_rows(), 100.0), "EUR/USD")
        assert sig is not None and sig.direction == "buy"
        risk = sig.entry - sig.sl
        assert risk > 0
        assert sig.tp1 == pytest.approx(sig.entry + 1.5 * risk)
        assert sig.tp2 == pytest.approx(sig.entry + 2.5 * risk)
        assert sig.tp3 == pytest.approx(sig.entry + 4.0 * risk)

    def test_configured_tp_multipliers_are_used(self):
        tp = {"tp1_mult": 2.0, "tp2_mult": 3.0, "tp3_mult": 5.0}
        sig = make(tp=tp).generate_signal(padded(bos_buy_rows(), 100.0), "EUR/USD")
        risk = sig.entry - sig.sl
        assert sig.tp1 == pytest.approx(sig.entry + 2.0 * risk)
        assert sig.tp2 == pytest.approx(sig.entry + 3.0 * risk)
        assert sig.tp3 == pytest.approx(sig.entry + 5.0 * risk)

    def test_garbage_tp_multipliers_fall_back_to_defaults(self):
        tp = {"tp1_mult": "ko'p", "tp2_mult": -1, "tp3_mult": None}
        sig = make(tp=tp).generate_signal(padded(bos_buy_rows(), 100.0), "EUR/USD")
        risk = sig.entry - sig.sl
        assert sig.tp1 == pytest.approx(sig.entry + 1.5 * risk)
        assert sig.tp2 == pytest.approx(sig.entry + 2.5 * risk)

    def test_short_history_gives_nothing(self):
        assert make().generate_signal(frame(bos_buy_rows()[:30]), "EUR/USD") is None

    def test_quality_below_threshold_gives_nothing(self):
        assert (
            make({"min_quality": 99.0}).generate_signal(
                padded(bos_buy_rows(), 100.0), "EUR/USD"
            )
            is None
        )


class TestSweepDirection:
    """Kitob: yuqoridagi likvidlik olinib (soya), tana pastda yopilsa -> SELL; pastki -> BUY."""

    def _last(self, o, h, lw, c):
        rows = zigzag([100, 110, 104, 115, 108, 114, 109, 113], step=8)
        rows.append((o, h, lw, c))
        return padded(rows, 100.0)

    def test_sweep_of_highs_is_a_sell_not_a_buy(self):
        sig = make().generate_signal(self._last(113.0, 115.0, 112.9, 113.5), "EUR/USD")
        assert sig is not None
        assert sig.direction == "sell"

    def test_sweep_of_lows_is_a_buy_not_a_sell(self):
        sig = make().generate_signal(self._last(113.0, 113.2, 107.5, 110.0), "EUR/USD")
        assert sig is not None
        assert sig.direction == "buy"

    def test_sweep_signals_stay_off_at_normal_quality(self):
        df = self._last(113.0, 115.0, 112.9, 113.5)
        assert make({"min_quality": 70.0}).generate_signal(df, "EUR/USD") is None

    def test_signal_mode_can_enable_sweeps_explicitly(self):
        df = self._last(113.0, 115.0, 112.9, 113.5)
        cfg = {"min_quality": 60.0, "signal_mode": "BOS + Sweep"}
        sig = make(cfg).generate_signal(df, "EUR/USD")
        assert sig is not None and sig.direction == "sell"


class TestHtfAlignment:
    def test_buy_against_bearish_htf_is_blocked_by_default(self):
        htf = trending_df(200, 140)
        assert (
            make().generate_signal(padded(bos_buy_rows(), 100.0), "EUR/USD", htf_df=htf)
            is None
        )

    def test_buy_with_bullish_htf_passes(self):
        htf = trending_df(140, 200)
        sig = make().generate_signal(
            padded(bos_buy_rows(), 100.0), "EUR/USD", htf_df=htf
        )
        assert sig is not None and sig.direction == "buy"

    def test_missing_htf_does_not_block(self):
        assert (
            make().generate_signal(
                padded(bos_buy_rows(), 100.0), "EUR/USD", htf_df=None
            )
            is not None
        )

    @pytest.mark.parametrize("mode", ["score", "off"])
    def test_old_behaviour_is_available(self, mode):
        htf = trending_df(200, 140)
        sig = make({"htf_alignment": mode}).generate_signal(
            padded(bos_buy_rows(), 100.0), "EUR/USD", htf_df=htf
        )
        assert sig is not None and sig.direction == "buy"

    def test_counter_trend_is_allowed_only_after_choch_with_short_targets(self):
        rows = zigzag([120, 110, 116, 105, 112, 100, 108, 103], step=8)
        rows.append(
            (103.0, 111.2, 102.9, 111.0)
        )  # pasayuvchi struktura yuqoriga sindi: CHoCH
        htf = trending_df(200, 140)
        sig = make({"min_quality": 0.0}).generate_signal(
            padded(rows, 120.0), "EUR/USD", htf_df=htf
        )
        assert sig is not None and sig.direction == "buy"
        assert "CHoCH" in sig.reason
        risk = sig.entry - sig.sl
        assert sig.tp1 == pytest.approx(
            sig.entry + 1.0 * risk
        )  # qisqa maqsad (trendga qarshi)
        assert sig.tp3 == pytest.approx(sig.entry + 2.0 * risk)

    def test_same_break_with_the_trend_is_not_marked_counter_trend(self):
        htf = trending_df(140, 200)
        sig = make().generate_signal(
            padded(bos_buy_rows(), 100.0), "EUR/USD", htf_df=htf
        )
        assert "CHoCH" not in sig.reason


class TestBookStrategies:
    PULL = {"signal_mode": "BOS + Pullback", "swing_len": 3, "min_quality": 50.0}

    def test_pullback_is_off_by_default(self):
        df = padded(list(pullback_frame().itertuples(index=False, name=None)), 100.0)
        assert make({"swing_len": 3}).generate_signal(df, "EUR/USD") is None

    def test_pullback_signal_after_bos_and_retracement(self):
        df = padded(list(pullback_frame().itertuples(index=False, name=None)), 100.0)
        sig = make(self.PULL).generate_signal(df, "EUR/USD")
        assert sig is not None
        assert sig.direction == "buy"
        assert "Pullback" in sig.reason and "Bullish Engulfing" in sig.reason
        assert sig.sl < 104 < sig.entry < sig.tp1 < sig.tp2 < sig.tp3
        assert sig.quality >= 50

    def test_pullback_flag_works_without_signal_mode_text(self):
        df = padded(list(pullback_frame().itertuples(index=False, name=None)), 100.0)
        sig = make(
            {"swing_len": 3, "min_quality": 50.0, "pullback_enabled": True}
        ).generate_signal(df, "EUR/USD")
        assert sig is not None and "Pullback" in sig.reason

    def test_pullback_obeys_htf_alignment(self):
        df = padded(list(pullback_frame().itertuples(index=False, name=None)), 100.0)
        htf = trending_df(200, 140)
        assert make(self.PULL).generate_signal(df, "EUR/USD", htf_df=htf) is None

    def test_pullback_takes_fibo_target_levels_from_config(self):
        df = padded(list(pullback_frame().itertuples(index=False, name=None)), 100.0)
        sig = make(dict(self.PULL, fibo_target_tp2=1.414)).generate_signal(
            df, "EUR/USD"
        )
        leg_low, leg_high = 103.95, 120.05
        assert sig.tp2 == pytest.approx(leg_low + 1.414 * (leg_high - leg_low), abs=0.3)

    def test_fibo_engulfing_sell_signal_matches_the_book(self):
        df = padded(
            list(fibo_engulf_frame().itertuples(index=False, name=None)), 3100.0
        )
        cfg = {
            "signal_mode": "Fibo Engulfing",
            "min_quality": 50.0,
            "min_rr": 1.0,
            "swing_len": 3,
        }
        sig = make(cfg).generate_signal(df, "XAU/USD")
        assert sig is not None and sig.direction == "sell"
        assert "Fibo+Engulfing" in sig.reason
        assert sig.tp1 == pytest.approx(3024.473, abs=0.01)
        assert sig.tp2 == pytest.approx(2981.379, abs=0.01)
        assert sig.sl > 3182.896

    def test_fibo_engulfing_is_off_by_default(self):
        df = padded(
            list(fibo_engulf_frame().itertuples(index=False, name=None)), 3100.0
        )
        assert (
            make({"min_rr": 1.0, "swing_len": 3}).generate_signal(df, "XAU/USD") is None
        )


class TestPoiHelpers:
    def test_order_block_counts_as_a_poi_next_to_fvg(self):
        rows = [(100.0, 100.4, 99.6, 100.1)] * 60
        rows.append((100.4, 100.5, 99.0, 99.2))
        rows.append((99.3, 103.5, 99.2, 103.2))
        rows += [(103.2, 103.8, 102.9, 103.5), (103.5, 104.0, 103.2, 103.9)]
        ind = make({"ob_strength": 1.5})
        poi = ind._poi(frame(rows), "buy", atr=1.0)
        assert poi["ob"] is not None and poi["ob"]["mitigated"] is False
        assert poi["has_poi"] is True


class TestFreshBreakOnly:
    """BOS = YANGI sinish. Eski pivotdan yuqorida turgan har bir sham BOS emas."""

    def _second_bar_above(self):
        rows = bos_buy_rows()
        rows.append(
            (116.5, 117.6, 116.4, 117.5)
        )  # oldingi sham ham pivotdan yuqorida yopilgan
        return padded(rows, 100.0)

    def test_first_break_candle_is_bos(self):
        res = make()._detect_structure_break(padded(bos_buy_rows(), 100.0))
        assert res["bos_up"] is True

    def test_continuation_above_the_pivot_is_not_a_new_bos(self):
        res = make()._detect_structure_break(self._second_bar_above())
        assert res["bos_up"] is False

    def test_old_behaviour_is_available(self):
        res = make({"bos_fresh_only": False})._detect_structure_break(
            self._second_bar_above()
        )
        assert res["bos_up"] is True

    def test_no_repeat_signal_on_continuation(self):
        assert make().generate_signal(self._second_bar_above(), "EUR/USD") is None

    def test_bearish_side_is_symmetric(self):
        rows = zigzag([120, 110, 116, 105, 112, 100, 108, 103], step=8)
        rows.append(
            (103.0, 103.1, 98.0, 98.5)
        )  # oxirgi pivot low (99.95) dan pastda yopildi
        rows.append((98.5, 98.6, 96.0, 96.5))
        df = padded(rows, 120.0)
        assert make()._detect_structure_break(df)["bos_down"] is False
        assert (
            make({"bos_fresh_only": False})._detect_structure_break(df)["bos_down"]
            is True
        )
        assert make()._detect_structure_break(df.iloc[:-1])["bos_down"] is True
