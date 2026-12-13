"""D3 to'lqini: v27.5 (Gemini) dagi, daraxtda yo'q funksiyalarni xavfsiz ko'chirish.

Qamrov:
  * utils/smc_fibo_patterns.py  - Engulfing, Order Block, Fibo 1.272/1.618 maqsadlari;
  * utils/smc_sessions.py       - sessiya ma'lumoti, current_session (v27.5 da yo'q
                                  edi), haqiqiy Osiyo diapazoni sweepi;
  * utils/psychology_guard.py   - ketma-ket zarar, overtrading, FOMO (zarar seriyasi
                                  vaqt bo'yicha qayta o'rnatiladi);
  * core/indicator.py           - smc.tp_mode, smc.asian_sweep, smc.session_bonus;
  * utils/risk_guard.py + MT5   - haftalik byudjetni savdo OLDIDAN tekshirish;
  * bot.py                      - risk.psychology darvozasi;
  * utils/profit_probability.py - foyda ehtimoli (binomial, bootstrap, Monte-Karlo).

``python -m unittest tests.test_d3_v275_port``.
"""

import os
import shutil
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest import mock

import numpy as np
import pandas as pd

from core.indicator import GeminiIndicator
from utils import mt5_client as mc
from utils import profit_probability as pp
from utils import psychology_guard as pg
from utils import risk_guard
from utils import shadow_journal as sj
from utils import smc_fibo_patterns as sfp
from utils import smc_sessions as ss
from tests.test_multi_account_trades import FakeMT5, TempDbCase

try:  # bot.py to'liq loyihani talab qiladi
    from tests.test_word_plan_compliance import BotCase, T0
except Exception:  # pragma: no cover
    BotCase = None
    T0 = None


def utc(hour, minute=0, day=10):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


# --------------------------------------------------------------------------------------
# smc_fibo_patterns
# --------------------------------------------------------------------------------------
def trend_frame(rows=40, up=True):
    idx = pd.date_range("2026-12-10", periods=rows, freq="15min")
    base = np.linspace(100.0, 120.0, rows) if up else np.linspace(120.0, 100.0, rows)
    return pd.DataFrame(
        {
            "open": base - 0.3,
            "high": base + 0.8,
            "low": base - 0.8,
            "close": base + 0.2,
        },
        index=idx,
    )


class FiboPatternTests(unittest.TestCase):
    def test_sell_levels_match_the_book_example(self):
        lv = sfp.calc_fibo_engulfing_levels("sell", 3058.349, 3182.896)
        self.assertAlmostEqual(lv["tp1_1272"], 3024.472, places=2)
        self.assertAlmostEqual(lv["tp2_1618"], 2981.379, places=2)
        self.assertEqual(lv["sl"], 3182.896)

    def test_buy_levels_mirror_the_sell_levels(self):
        lv = sfp.calc_fibo_engulfing_levels("buy", 100.0, 110.0)
        self.assertAlmostEqual(lv["tp1_1272"], 112.72)
        self.assertAlmostEqual(lv["tp2_1618"], 116.18)
        self.assertAlmostEqual(lv["entry_min"], 103.82)
        self.assertAlmostEqual(lv["entry_max"], 107.86)
        self.assertEqual(lv["sl"], 100.0)

    def test_invalid_range_gives_no_levels(self):
        self.assertEqual(sfp.calc_fibo_engulfing_levels("buy", 110.0, 100.0), {})
        self.assertEqual(sfp.calc_fibo_engulfing_levels("sell", 100.0, 100.0), {})

    def test_bullish_engulfing_is_detected(self):
        df = trend_frame()
        df.iloc[-2, df.columns.get_loc("open")] = 119.5
        df.iloc[-2, df.columns.get_loc("close")] = 119.0
        df.iloc[-1, df.columns.get_loc("open")] = 118.9
        df.iloc[-1, df.columns.get_loc("close")] = 120.2
        res = sfp.detect_engulfing(df)
        self.assertTrue(res["bullish_engulfing"])
        self.assertFalse(res["bearish_engulfing"])

    def test_bearish_engulfing_is_detected(self):
        df = trend_frame()
        df.iloc[-2, df.columns.get_loc("open")] = 119.0
        df.iloc[-2, df.columns.get_loc("close")] = 119.5
        df.iloc[-1, df.columns.get_loc("open")] = 119.6
        df.iloc[-1, df.columns.get_loc("close")] = 118.8
        self.assertTrue(sfp.detect_engulfing(df)["bearish_engulfing"])

    def test_engulfing_needs_two_candles(self):
        self.assertEqual(
            sfp.detect_engulfing(trend_frame(1)),
            {"bullish_engulfing": False, "bearish_engulfing": False},
        )
        self.assertEqual(
            sfp.detect_engulfing(None),
            {"bullish_engulfing": False, "bearish_engulfing": False},
        )

    def test_order_block_is_found_before_an_impulse(self):
        df = trend_frame()
        df.iloc[-2, df.columns.get_loc("open")] = 119.5
        df.iloc[-2, df.columns.get_loc("close")] = 119.0
        df.iloc[-1, df.columns.get_loc("open")] = 118.9
        df.iloc[-1, df.columns.get_loc("close")] = 120.2
        self.assertIsNotNone(sfp.detect_order_blocks(df)["bullish"])

    def test_order_block_needs_enough_candles(self):
        self.assertEqual(
            sfp.detect_order_blocks(trend_frame(3)), {"bullish": None, "bearish": None}
        )


# --------------------------------------------------------------------------------------
# smc_sessions
# --------------------------------------------------------------------------------------
def asian_frame(n=60, start="2026-12-10 00:00"):
    """Osiyo (00-05 UTC) diapazoni 99..101, keyingi shamlar 99.5..100.5."""
    idx = pd.date_range(start, periods=n, freq="15min")
    high, low = [], []
    for ts in idx:
        asian = ts.hour < 5
        high.append(101.0 if asian else 100.5)
        low.append(99.0 if asian else 99.5)
    df = pd.DataFrame(
        {"open": 100.0, "high": high, "low": low, "close": 100.0}, index=idx
    )
    return df


def set_last(df, **vals):
    df = df.copy()
    for col, val in vals.items():
        df.iloc[-1, df.columns.get_loc(col)] = val
    return df


class SessionInfoTests(unittest.TestCase):
    def test_london_killzone(self):
        info = ss.get_session_info(utc(8, 30))
        self.assertEqual(
            (info["session"], info["killzone"], info["quality_bonus"], info["avoid"]),
            ("London", True, 10.0, False),
        )

    def test_new_york_killzone(self):
        info = ss.get_session_info(utc(13, 15))
        self.assertEqual((info["session"], info["killzone"]), ("New York", True))

    def test_ny_lunch_is_to_be_avoided(self):
        info = ss.get_session_info(utc(16, 30))
        self.assertEqual(
            (info["session"], info["killzone"], info["quality_bonus"], info["avoid"]),
            ("NY Lunch", False, -5.0, True),
        )

    def test_asian_and_off_killzone(self):
        self.assertEqual(ss.get_session_info(utc(2))["session"], "Asian")
        self.assertEqual(ss.get_session_info(utc(11))["session"], "Off-Killzone")

    def test_window_edges(self):
        self.assertEqual(ss.get_session_info(utc(7, 0))["session"], "London")
        self.assertEqual(ss.get_session_info(utc(10, 0))["session"], "Off-Killzone")
        self.assertEqual(ss.get_session_info(utc(5, 0))["session"], "Off-Killzone")

    def test_naive_time_is_utc_and_aware_time_is_converted(self):
        self.assertEqual(
            ss.get_session_info(datetime(2026, 12, 10, 8, 30))["session"], "London"
        )
        tashkent = timezone(timedelta(hours=5))
        aware = datetime(2026, 12, 10, 13, 30, tzinfo=tashkent)  # 08:30 UTC
        self.assertEqual(ss.get_session_info(aware)["session"], "London")

    def test_current_session_has_name_key(self):
        """v27.5 bot.py shuni import qilardi, lekin u yo'q edi (ImportError)."""
        info = ss.current_session(utc(8, 30))
        self.assertEqual(info["name"], "London")
        self.assertTrue(info["killzone"])

    def test_current_session_without_argument_works(self):
        self.assertIn("name", ss.current_session())


class AsianSweepTests(unittest.TestCase):
    def test_lookback_version_is_kept_for_compatibility(self):
        df = trend_frame(30)
        prev_low = df.iloc[-21:-1]["low"].min()
        df.iloc[-1, df.columns.get_loc("low")] = prev_low - 1.0
        df.iloc[-1, df.columns.get_loc("close")] = prev_low + 0.5
        self.assertTrue(ss.detect_asian_sweep(df)["swept_asian_low"])

    def test_lookback_version_needs_data(self):
        self.assertEqual(
            ss.detect_asian_sweep(trend_frame(5)),
            {"swept_asian_high": False, "swept_asian_low": False},
        )

    def test_real_window_high_sweep(self):
        df = set_last(asian_frame(), high=101.6, close=100.4)
        res = ss.detect_asian_range_sweep(df)
        self.assertTrue(res["swept_asian_high"])
        self.assertFalse(res["swept_asian_low"])
        self.assertTrue(res["formed"])
        self.assertEqual((res["asian_high"], res["asian_low"]), (101.0, 99.0))

    def test_real_window_low_sweep(self):
        df = set_last(asian_frame(), low=98.4, close=99.4)
        res = ss.detect_asian_range_sweep(df)
        self.assertTrue(res["swept_asian_low"])
        self.assertFalse(res["swept_asian_high"])

    def test_breakout_without_return_is_not_a_sweep(self):
        df = set_last(asian_frame(), high=101.6, close=101.3)
        res = ss.detect_asian_range_sweep(df)
        self.assertFalse(res["swept_asian_high"])

    def test_no_sweep_when_price_stays_inside(self):
        res = ss.detect_asian_range_sweep(asian_frame())
        self.assertEqual(
            (res["swept_asian_high"], res["swept_asian_low"]), (False, False)
        )
        self.assertTrue(res["formed"])

    def test_range_is_not_formed_during_the_asian_session(self):
        df = set_last(asian_frame(10), high=101.6, close=100.4)  # oxirgi sham 02:15 UTC
        res = ss.detect_asian_range_sweep(df)
        self.assertFalse(res["formed"])
        self.assertFalse(res["swept_asian_high"])

    def test_latest_day_window_is_used_over_several_days(self):
        df = asian_frame(150, start="2026-12-09 00:00")  # oxirgi sham 2026-12-10 13:15
        df = set_last(df, high=101.6, close=100.4)
        res = ss.detect_asian_range_sweep(df)
        self.assertTrue(res["swept_asian_high"])

    def test_timezone_aware_index_is_converted_to_utc(self):
        df = set_last(asian_frame(), high=101.6, close=100.4)
        df.index = df.index.tz_localize("UTC").tz_convert("Asia/Tashkent")
        self.assertTrue(ss.detect_asian_range_sweep(df)["swept_asian_high"])

    def test_plain_index_falls_back_to_the_lookback_version(self):
        df = trend_frame(30).reset_index(drop=True)
        prev_low = df.iloc[-21:-1]["low"].min()
        df.iloc[-1, df.columns.get_loc("low")] = prev_low - 1.0
        df.iloc[-1, df.columns.get_loc("close")] = prev_low + 0.5
        res = ss.detect_asian_range_sweep(df)
        self.assertFalse(res["formed"])
        self.assertTrue(res["swept_asian_low"])

    def test_empty_or_none_is_safe(self):
        for bad in (None, pd.DataFrame()):
            res = ss.detect_asian_range_sweep(bad)
            self.assertEqual(
                (res["swept_asian_high"], res["swept_asian_low"]), (False, False)
            )


# --------------------------------------------------------------------------------------
# psychology_guard
# --------------------------------------------------------------------------------------
class CheckPsychologyTests(unittest.TestCase):
    def test_all_clear(self):
        ok, msg = pg.check_trading_psychology()
        self.assertTrue(ok)
        self.assertTrue(msg)

    def test_two_losses_in_a_row_stop_trading(self):
        ok, msg = pg.check_trading_psychology(loss_streak=2, max_consecutive_losses=2)
        self.assertFalse(ok)
        self.assertIn("2", msg)

    def test_overtrading_limit(self):
        ok, msg = pg.check_trading_psychology(daily_trades=6, max_daily_trades=6)
        self.assertFalse(ok)
        self.assertIn("Overtrading", msg)

    def test_fomo_only_above_the_limit(self):
        self.assertFalse(pg.check_trading_psychology(chasing_atr=1.6)[0])
        self.assertTrue(pg.check_trading_psychology(chasing_atr=1.5)[0])

    def test_zero_limit_disables_a_rule(self):
        self.assertTrue(
            pg.check_trading_psychology(
                loss_streak=9,
                daily_trades=99,
                chasing_atr=9.0,
                max_consecutive_losses=0,
                max_daily_trades=0,
                max_chase_atr=0.0,
            )[0]
        )


class ChasingAtrTests(unittest.TestCase):
    def levels(self, direction):
        return sfp.calc_fibo_engulfing_levels(direction, 100.0, 110.0)

    def test_buy_above_the_zone(self):
        self.assertAlmostEqual(
            pg.chasing_atr("buy", 110.0, self.levels("buy"), 1.0), 2.14, places=2
        )

    def test_buy_inside_or_below_the_zone_is_not_chasing(self):
        self.assertEqual(pg.chasing_atr("buy", 105.0, self.levels("buy"), 1.0), 0.0)
        self.assertEqual(pg.chasing_atr("buy", 101.0, self.levels("buy"), 1.0), 0.0)

    def test_sell_below_the_zone(self):
        self.assertAlmostEqual(
            pg.chasing_atr("sell", 100.0, self.levels("sell"), 1.0), 2.14, places=2
        )

    def test_sell_inside_the_zone_is_not_chasing(self):
        self.assertEqual(pg.chasing_atr("sell", 104.0, self.levels("sell"), 1.0), 0.0)

    def test_bad_input_is_zero(self):
        lv = self.levels("buy")
        for args in (
            ("buy", 110.0, lv, 0.0),
            ("buy", 110.0, {}, 1.0),
            ("buy", float("nan"), lv, 1.0),
            ("buy", 110.0, lv, float("nan")),
            ("hold", 110.0, lv, 1.0),
            ("buy", 110.0, None, 1.0),
        ):
            with self.subTest(args=args):
                self.assertEqual(pg.chasing_atr(*args), 0.0)

    def test_distance_scales_with_atr(self):
        self.assertAlmostEqual(
            pg.chasing_atr("buy", 110.0, self.levels("buy"), 2.0), 1.07, places=2
        )


class LossStreakTests(unittest.TestCase):
    NOW = utc(12, 0)

    def row(self, hhmm, result, day="2026-12-10"):
        return {"time": f"{day} {hhmm}", "result": result}

    def test_two_recent_losses(self):
        rows = [self.row("08:00", "LOSS (SL)"), self.row("09:30", "LOSS (SL)")]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 12), 2)

    def test_a_win_resets_the_streak(self):
        rows = [
            self.row("07:00", "LOSS (SL)"),
            self.row("08:00", "WIN (TP1)"),
            self.row("09:00", "LOSS (SL)"),
        ]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 12), 1)

    def test_losses_before_a_win_do_not_count(self):
        rows = [self.row("07:00", "LOSS (SL)"), self.row("09:00", "WIN (TP1)")]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 12), 0)

    def test_old_losses_expire_by_time(self):
        """Vaqt bo'yicha qayta o'rnatish (v27.5 da faqat g'alaba bilan tugardi)."""
        rows = [
            self.row("08:00", "LOSS (SL)", day="2026-12-09"),
            self.row("09:00", "LOSS (SL)", day="2026-12-09"),
        ]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 12), 0)

    def test_pending_and_skipped_rows_are_ignored(self):
        rows = [
            self.row("08:00", "LOSS (SL)"),
            self.row("08:30", "PENDING"),
            self.row("09:00", "SKIP"),
            self.row("09:30", "LOSS (SL)"),
        ]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 12), 2)

    def test_unsorted_rows_are_sorted_by_time(self):
        rows = [self.row("09:00", "LOSS (SL)"), self.row("08:00", "WIN (TP1)")]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 12), 1)

    def test_broken_rows_and_inputs_are_safe(self):
        rows = [{"time": "kecha", "result": "LOSS"}, {"result": "LOSS"}, "x", None]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 12), 0)
        self.assertEqual(pg.loss_streak_from_rows(None, self.NOW, 12), 0)
        self.assertEqual(pg.loss_streak_from_rows([], self.NOW, 12), 0)

    def test_short_result_names_are_understood(self):
        rows = [self.row("08:00", "SL"), self.row("09:00", "sl")]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 12), 2)

    def test_non_positive_window_uses_the_default(self):
        rows = [self.row("08:00", "LOSS (SL)"), self.row("09:00", "LOSS (SL)")]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 0), 2)

    def test_seconds_in_time_are_accepted(self):
        rows = [self.row("08:00:30", "LOSS (SL)")]
        self.assertEqual(pg.loss_streak_from_rows(rows, self.NOW, 12), 1)


class DailyTradeCountTests(unittest.TestCase):
    def test_skipped_signals_do_not_count(self):
        rows = [{"result": "PENDING"}, {"result": "SKIP"}, {"result": "LOSS (SL)"}]
        self.assertEqual(pg.daily_trade_count(rows), 2)

    def test_bad_input_is_zero(self):
        self.assertEqual(pg.daily_trade_count(None), 0)
        self.assertEqual(pg.daily_trade_count("x"), 0)
        self.assertEqual(pg.daily_trade_count([None, 1]), 0)


class PsychologySettingsTests(unittest.TestCase):
    def test_defaults(self):
        s = pg.psychology_settings({})
        self.assertEqual(
            s,
            {
                "mode": "warn",
                "max_consecutive_losses": 2,
                "streak_window_hours": 12.0,
                "max_daily_trades": 6,
                "max_chase_atr": 1.5,
            },
        )

    def test_values_from_config(self):
        cfg = {
            "risk": {
                "psychology": {
                    "mode": "BLOCK",
                    "max_daily_trades": 3,
                    "max_chase_atr": 2,
                    "streak_window_hours": 6,
                    "max_consecutive_losses": 3,
                }
            }
        }
        s = pg.psychology_settings(cfg)
        self.assertEqual(
            (
                s["mode"],
                s["max_daily_trades"],
                s["max_chase_atr"],
                s["streak_window_hours"],
                s["max_consecutive_losses"],
            ),
            ("block", 3, 2.0, 6.0, 3),
        )

    def test_short_form_string(self):
        self.assertEqual(
            pg.psychology_settings({"risk": {"psychology": "off"}})["mode"], "off"
        )

    def test_invalid_values_fall_back_to_defaults(self):
        cfg = {
            "risk": {
                "psychology": {
                    "mode": "yo'q",
                    "max_daily_trades": -1,
                    "max_chase_atr": float("nan"),
                    "streak_window_hours": "x",
                    "max_consecutive_losses": None,
                }
            }
        }
        s = pg.psychology_settings(cfg)
        self.assertEqual(s, pg.psychology_settings({}))

    def test_zero_is_a_valid_value(self):
        cfg = {"risk": {"psychology": {"max_daily_trades": 0, "max_chase_atr": 0}}}
        s = pg.psychology_settings(cfg)
        self.assertEqual((s["max_daily_trades"], s["max_chase_atr"]), (0, 0.0))

    def test_broken_config_is_safe(self):
        for cfg in (None, [], {"risk": None}, {"risk": {"psychology": [1]}}):
            self.assertEqual(pg.psychology_settings(cfg)["mode"], "warn")


class PsychologyVerdictTests(unittest.TestCase):
    def settings(self, **kw):
        cfg = {"risk": {"psychology": kw}}
        return pg.psychology_settings(cfg)

    def test_off(self):
        self.assertEqual(
            pg.psychology_verdict(self.settings(mode="off"), 9, 99, 9.0),
            ("off", "", ""),
        )

    def test_clear(self):
        self.assertEqual(
            pg.psychology_verdict(self.settings(), 0, 0, 0.0), ("ok", "", "")
        )

    def test_warn_mode_reports_but_does_not_block(self):
        status, note, tag = pg.psychology_verdict(self.settings(mode="warn"), 2, 0, 0.0)
        self.assertEqual(status, "warn")
        self.assertIn("2", note)
        self.assertTrue(tag.startswith("⚠"))

    def test_block_mode(self):
        status, note, _ = pg.psychology_verdict(self.settings(mode="block"), 2, 0, 0.0)
        self.assertEqual(status, "block")
        self.assertTrue(note)

    def test_priority_streak_then_overtrading_then_fomo(self):
        s = self.settings(mode="block")
        self.assertIn("zarar", pg.psychology_verdict(s, 2, 6, 3.0)[1])
        self.assertIn("Overtrading", pg.psychology_verdict(s, 0, 6, 3.0)[1])
        self.assertIn("FOMO", pg.psychology_verdict(s, 0, 0, 3.0)[1])

    def test_tags_are_short(self):
        s = self.settings(mode="warn")
        for args in ((2, 0, 0.0), (0, 6, 0.0), (0, 0, 2.2)):
            with self.subTest(args=args):
                self.assertLess(len(pg.psychology_verdict(s, *args)[2]), 40)

    def test_disabled_rule_does_not_trigger(self):
        s = self.settings(mode="block", max_consecutive_losses=0)
        self.assertEqual(pg.psychology_verdict(s, 9, 0, 0.0)[0], "ok")


# --------------------------------------------------------------------------------------
# Indikator ulanishi
# --------------------------------------------------------------------------------------
def indicator(smc=None):
    cfg = {"min_quality": 40.0}
    cfg.update(smc or {})
    return GeminiIndicator({"smc": cfg, "tp": {}})


class TargetsTests(unittest.TestCase):
    MULTS = (1.5, 2.5, 4.0)

    def test_default_mode_is_plain_risk_multiples(self):
        tp = indicator()._targets("buy", 103.0, 4.0, self.MULTS, 100.0, 110.0)
        self.assertEqual(tp, (109.0, 113.0, 119.0))

    def test_fibo_mode_buy(self):
        tp = indicator({"tp_mode": "fibo"})._targets(
            "buy", 103.0, 4.0, self.MULTS, 100.0, 110.0
        )
        self.assertAlmostEqual(tp[0], 112.72)
        self.assertAlmostEqual(tp[1], 116.18)
        self.assertGreater(tp[2], tp[1])

    def test_fibo_mode_sell(self):
        tp = indicator({"tp_mode": "fibo"})._targets(
            "sell", 107.0, 4.0, self.MULTS, 100.0, 110.0
        )
        self.assertAlmostEqual(tp[0], 97.28)
        self.assertAlmostEqual(tp[1], 93.82)
        self.assertLess(tp[2], tp[1])

    def test_fibo_falls_back_when_tp1_is_closer_than_one_risk(self):
        """Narx diapazon tepasida: fibo TP1 ~0.4R bo'lardi -> RR ga qaytiladi."""
        tp = indicator({"tp_mode": "fibo"})._targets(
            "buy", 109.0, 10.0, self.MULTS, 100.0, 110.0
        )
        self.assertEqual(tp, (124.0, 134.0, 149.0))

    def test_fibo_falls_back_when_tp2_is_too_far(self):
        tp = indicator({"tp_mode": "fibo"})._targets(
            "buy", 103.0, 0.5, self.MULTS, 100.0, 110.0
        )
        self.assertEqual(tp, (103.75, 104.25, 105.0))

    def test_max_rr_is_configurable(self):
        tp = indicator({"tp_mode": "fibo", "fibo_tp_max_rr": 100})._targets(
            "buy", 103.0, 0.5, self.MULTS, 100.0, 110.0
        )
        self.assertAlmostEqual(tp[0], 112.72)

    def test_counter_trend_keeps_short_targets(self):
        tp = indicator({"tp_mode": "fibo"})._targets(
            "buy", 103.0, 4.0, (1.0, 1.5, 2.0), 100.0, 110.0, counter=True
        )
        self.assertEqual(tp, (107.0, 109.0, 111.0))

    def test_bad_numbers_fall_back(self):
        ind = indicator({"tp_mode": "fibo"})
        for low, high in ((110.0, 100.0), (float("nan"), 110.0), (100.0, float("inf"))):
            with self.subTest(low=low, high=high):
                tp = ind._targets("buy", 103.0, 4.0, self.MULTS, low, high)
                self.assertEqual(tp, (109.0, 113.0, 119.0))

    def test_unknown_mode_is_plain_rr(self):
        tp = indicator({"tp_mode": "xyz"})._targets(
            "buy", 103.0, 4.0, self.MULTS, 100.0, 110.0
        )
        self.assertEqual(tp, (109.0, 113.0, 119.0))


def flat_frame(n=130, price=100.0):
    rows = [(price, price + 0.2, price - 0.2, price)] * n
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"])


class IndicatorWiringTests(unittest.TestCase):
    def test_fibo_tp_mode_still_gives_ordered_targets_in_generate_signal(self):
        from tests.test_indicator_book_rules import bos_buy_rows, padded

        sig = indicator({"tp_mode": "fibo"}).generate_signal(
            padded(bos_buy_rows(), 100.0), "EUR/USD"
        )
        self.assertIsNotNone(sig)
        self.assertLess(sig.entry, sig.tp1)
        self.assertLess(sig.tp1, sig.tp2)
        self.assertLess(sig.tp2, sig.tp3)

    def test_default_targets_are_unchanged(self):
        from tests.test_indicator_book_rules import bos_buy_rows, padded

        sig = indicator().generate_signal(padded(bos_buy_rows(), 100.0), "EUR/USD")
        risk = sig.entry - sig.sl
        self.assertAlmostEqual(sig.tp1, sig.entry + 1.5 * risk)

    def test_asian_sweep_is_off_by_default(self):
        ind = indicator()
        with mock.patch(
            "utils.smc_sessions.detect_asian_range_sweep",
            return_value={"swept_asian_high": False, "swept_asian_low": True},
        ):
            self.assertEqual(ind._asian_flags(flat_frame()), (False, False))

    def test_asian_sweep_flags_when_enabled(self):
        ind = indicator({"asian_sweep": True})
        with mock.patch(
            "utils.smc_sessions.detect_asian_range_sweep",
            return_value={"swept_asian_high": False, "swept_asian_low": True},
        ):
            self.assertEqual(ind._asian_flags(flat_frame()), (False, True))

    def test_asian_low_sweep_can_trigger_a_buy(self):
        flat = flat_frame()
        self.assertIsNone(
            indicator({"min_quality": 90}).generate_signal(flat, "EUR/USD")
        )
        ind = indicator({"asian_sweep": True, "min_quality": 0})
        with mock.patch.object(ind, "_asian_flags", return_value=(False, True)):
            sig = ind.generate_signal(flat, "EUR/USD")
        self.assertIsNotNone(sig)
        self.assertEqual(sig.direction, "buy")
        self.assertIn("Osiyo", sig.reason)

    def test_asian_high_sweep_can_trigger_a_sell(self):
        ind = indicator({"asian_sweep": True, "min_quality": 0})
        with mock.patch.object(ind, "_asian_flags", return_value=(True, False)):
            sig = ind.generate_signal(flat_frame(), "EUR/USD")
        self.assertIsNotNone(sig)
        self.assertEqual(sig.direction, "sell")

    def test_asian_flags_survive_errors(self):
        ind = indicator({"asian_sweep": True})
        with mock.patch(
            "utils.smc_sessions.detect_asian_range_sweep", side_effect=RuntimeError("x")
        ):
            self.assertEqual(ind._asian_flags(flat_frame()), (False, False))

    def test_session_bonus_off_by_default(self):
        df = asian_frame(40, start="2026-12-10 00:00")
        df.index = pd.date_range("2026-12-10 07:00", periods=40, freq="15min")
        self.assertEqual(indicator()._session_bonus(df), 0.0)

    def test_session_bonus_uses_the_last_candle_time(self):
        ind = indicator({"session_bonus": True})
        london = asian_frame(10)
        london.index = pd.date_range(
            "2026-12-10 07:00", periods=10, freq="15min"
        )  # oxirgi sham 09:15
        lunch = asian_frame(10)
        lunch.index = pd.date_range(
            "2026-12-10 15:30", periods=10, freq="15min"
        )  # oxirgi sham 17:45
        self.assertEqual(ind._session_bonus(london), 10.0)
        self.assertEqual(ind._session_bonus(lunch), -5.0)

    def test_session_bonus_with_plain_index_is_a_known_value(self):
        ind = indicator({"session_bonus": True})
        self.assertIn(ind._session_bonus(flat_frame()), (10.0, 0.0, -5.0))

    def test_session_bonus_is_added_to_quality(self):
        from tests.test_indicator_book_rules import bos_buy_rows, padded

        df = padded(bos_buy_rows(), 100.0)
        base = indicator().generate_signal(df, "EUR/USD").quality
        ind = indicator({"session_bonus": True})
        with mock.patch.object(ind, "_session_bonus", return_value=-5.0):
            sig = ind.generate_signal(df, "EUR/USD")
        self.assertAlmostEqual(sig.quality, base - 5.0)

    def test_session_bonus_is_capped_at_100(self):
        from tests.test_indicator_book_rules import bos_buy_rows, padded

        ind = indicator({"session_bonus": True})
        with mock.patch.object(ind, "_session_bonus", return_value=500.0):
            sig = ind.generate_signal(padded(bos_buy_rows(), 100.0), "EUR/USD")
        self.assertLessEqual(sig.quality, 100.0)


# --------------------------------------------------------------------------------------
# Haftalik byudjet
# --------------------------------------------------------------------------------------
class WeekBudgetTests(unittest.TestCase):
    def test_limit_zero_is_off(self):
        self.assertEqual(
            risk_guard.week_budget_check(-500.0, 1000.0, 0.0, 99.0)[0], True
        )

    def test_budget_is_enough(self):
        ok, left, _ = risk_guard.week_budget_check(-40.0, 1000.0, 6.0, 15.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(left, 20.0)

    def test_budget_is_not_enough(self):
        ok, left, why = risk_guard.week_budget_check(-40.0, 1000.0, 6.0, 25.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(left, 20.0)
        self.assertIn("Haftalik", why)
        self.assertIn("20.00", why)

    def test_profit_does_not_raise_the_budget(self):
        ok, left, _ = risk_guard.week_budget_check(300.0, 1000.0, 6.0, 61.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(left, 60.0)

    def test_exactly_the_remaining_budget_is_allowed(self):
        self.assertTrue(risk_guard.week_budget_check(-40.0, 1000.0, 6.0, 20.0)[0])

    def test_bad_numbers_are_refused(self):
        for args in (
            (float("nan"), 1000.0, 6.0, 10.0),
            (-10.0, 0.0, 6.0, 10.0),
            (-10.0, float("nan"), 6.0, 10.0),
            (-10.0, 1000.0, 6.0, float("nan")),
        ):
            with self.subTest(args=args):
                self.assertFalse(risk_guard.week_budget_check(*args)[0])


class WeekBudgetMT5Tests(TempDbCase):
    """open_trade: haftalik byudjet yetmasa savdo ochilmaydi (kunlik kabi)."""

    def setUp(self):
        super().setUp()

        class LossMT5(FakeMT5):
            def history_deals_get(inner, a, b):
                return [
                    NS(
                        type=1,
                        entry=1,
                        profit=-45.0,
                        position_id=7,
                        time=int(b.timestamp()) - 60,
                        commission=0.0,
                        swap=0.0,
                        fee=0.0,
                    )
                ]

        self.fake = LossMT5({1001: 1000.0})
        for patcher in (
            mock.patch.object(mc, "mt5", self.fake),
            mock.patch.object(mc, "MT5_AVAILABLE", True),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.db.set_setting("mt5_enabled", "1")
        self.db.set_setting("mt5_daily_dd_pct", "50")
        self.db.set_setting("mt5_total_dd_pct", "0")
        self.client = mc.MT5Client(self.db)
        self.client.add_or_update_account(1001, "pw", "S", set_active=True)
        self.client.connect_account(
            self.client.list_accounts()[0]["id"], set_active=True
        )

    def open(self, risk):
        return self.client.open_trade(
            "EUR/USD", "buy", None, 1.0982, 1.1042, risk_perc=risk
        )

    def test_trade_is_refused_when_the_week_budget_is_not_enough(self):
        res = self.open(2.0)  # $20 > qolgan ~$17.7
        self.assertFalse(res["ok"])
        self.assertIn("Haftalik", res["error"])
        self.assertEqual(self.fake.orders, [])

    def test_smaller_trade_fits_the_budget(self):
        res = self.open(1.0)  # $10
        self.assertTrue(res["ok"], res)

    def test_precheck_switch_disables_it(self):
        self.db.set_setting("mt5_daily_dd_precheck", "0")
        self.assertTrue(self.open(2.0)["ok"])

    def test_weekly_limit_zero_disables_it(self):
        self.db.set_setting("mt5_weekly_dd_pct", "0")
        self.assertTrue(self.open(2.0)["ok"])


# --------------------------------------------------------------------------------------
# Bot darvozasi
# --------------------------------------------------------------------------------------
def chase_frame(n=120):
    """Avval yassi (~100), oxirgi 20 shamda 110 gacha keskin o'sish (BUY uchun FOMO)."""
    ramp = min(20, n)
    idx = pd.date_range("2026-12-09 05:00", periods=n, freq="15min", tz="UTC")
    close = np.concatenate([np.full(n - ramp, 100.0), np.linspace(100.5, 110.0, ramp)])
    return pd.DataFrame(
        {"open": close - 0.05, "high": close + 0.2, "low": close - 0.2, "close": close},
        index=idx,
    )


def make_sig(**kw):
    base = dict(
        direction="buy",
        entry=110.0,
        sl=99.0,
        tp1=120.0,
        tp2=125.0,
        tp3=130.0,
        quality=80.0,
        reason="BOS",
        timestamp=None,
        symbol="EUR/USD",
    )
    base.update(kw)
    return NS(**base)


@unittest.skipIf(BotCase is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class PsychologyGateTests(BotCase):
    def bot(self, mode="warn", **extra):
        bot = self.make_bot()
        psych = {"mode": mode}
        psych.update(extra)
        bot.cfg["risk"] = {"psychology": psych}
        bot.db.get_signal_journal.return_value = []
        bot.db.get_today_signals.return_value = []
        return bot

    def losses(self):
        return [
            {"time": "2026-12-09 08:00", "result": "LOSS (SL)"},
            {"time": "2026-12-09 09:00", "result": "LOSS (SL)"},
        ]

    async def test_off_does_nothing(self):
        bot = self.bot("off")
        bot.db.get_signal_journal.return_value = self.losses()
        self.assertEqual(
            await bot._psychology_gate("EUR/USD", make_sig(), chase_frame()),
            ("ok", "", ""),
        )

    async def test_warn_mode_passes_with_a_note(self):
        bot = self.bot("warn", max_chase_atr=0)
        bot.db.get_signal_journal.return_value = self.losses()
        status, note, _ = await bot._psychology_gate(
            "EUR/USD", make_sig(), chase_frame()
        )
        self.assertEqual(status, "ok")
        self.assertIn("zarar", note)

    async def test_block_mode_blocks_after_two_losses(self):
        bot = self.bot("block", max_chase_atr=0)
        bot.db.get_signal_journal.return_value = self.losses()
        status, note, _ = await bot._psychology_gate(
            "EUR/USD", make_sig(), chase_frame()
        )
        self.assertEqual(status, "psychology")
        self.assertIn("zarar", note)

    async def test_old_losses_do_not_block(self):
        bot = self.bot("block", max_chase_atr=0)
        bot.db.get_signal_journal.return_value = [
            {"time": "2026-12-08 08:00", "result": "LOSS (SL)"},
            {"time": "2026-12-08 09:00", "result": "LOSS (SL)"},
        ]
        self.assertEqual(
            (await bot._psychology_gate("EUR/USD", make_sig(), chase_frame()))[0], "ok"
        )

    async def test_overtrading_blocks(self):
        bot = self.bot("block", max_chase_atr=0, max_daily_trades=3)
        bot.db.get_today_signals.return_value = [{"result": "PENDING"}] * 3
        status, note, _ = await bot._psychology_gate(
            "EUR/USD", make_sig(), chase_frame()
        )
        self.assertEqual(status, "psychology")
        self.assertIn("Overtrading", note)

    async def test_fomo_blocks_when_price_ran_away_from_the_zone(self):
        bot = self.bot("block")
        status, note, _ = await bot._psychology_gate(
            "EUR/USD", make_sig(), chase_frame()
        )
        self.assertEqual(status, "psychology")
        self.assertIn("FOMO", note)

    async def test_entry_inside_the_zone_is_fine(self):
        bot = self.bot("block")
        sig = make_sig(entry=106.0)
        self.assertEqual(
            (await bot._psychology_gate("EUR/USD", sig, chase_frame()))[0], "ok"
        )

    async def test_short_frame_gives_no_fomo(self):
        bot = self.bot("block")
        short = chase_frame(10)
        self.assertEqual(
            (await bot._psychology_gate("EUR/USD", make_sig(), short))[0], "ok"
        )

    async def test_database_errors_do_not_stop_trading(self):
        bot = self.bot("block", max_chase_atr=0)
        bot.db.get_signal_journal.side_effect = RuntimeError("db")
        bot.db.get_today_signals.side_effect = RuntimeError("db")
        self.assertEqual(
            (await bot._psychology_gate("EUR/USD", make_sig(), chase_frame()))[0], "ok"
        )

    async def test_review_signal_blocks_before_the_ai_is_called(self):
        bot = self.bot("block", max_chase_atr=0)
        bot.db.get_signal_journal.return_value = self.losses()
        status, ai = await bot._review_signal(
            "EUR/USD", make_sig(entry=1.1), chase_frame()
        )
        self.assertEqual((status, ai), ("psychology", None))
        bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()
        bot.telegram.send.assert_awaited_once()

    async def test_block_notice_is_sent_once_per_day(self):
        bot = self.bot("block", max_chase_atr=0)
        bot.db.get_signal_journal.return_value = self.losses()
        for _ in range(3):
            await bot._review_signal("EUR/USD", make_sig(entry=1.1), chase_frame())
        self.assertEqual(bot.telegram.send.await_count, 1)

    async def _webhook(self, bot):
        import time

        item = {
            "symbol": "EUR/USD",
            "direction": "buy",
            "entry": 1.1,
            "sl": 1.09,
            "tp1": 1.115,
            "reason": "TV",
            "received_at": time.time(),
        }
        return await bot._process_webhook_item(item)

    async def test_webhook_is_blocked_in_block_mode(self):
        bot = self.bot("block", max_chase_atr=0)
        bot.db.get_signal_journal.return_value = self.losses()
        self.assertEqual(await self._webhook(bot), "blocked")
        bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()

    async def test_webhook_passes_in_warn_mode(self):
        bot = self.bot("warn", max_chase_atr=0)
        bot.db.get_signal_journal.return_value = self.losses()
        self.assertEqual(await self._webhook(bot), "sent")

    async def test_warn_tag_is_added_to_the_reason(self):
        bot = self.bot("warn", max_chase_atr=0)
        bot.db.get_signal_journal.return_value = self.losses()
        sig = make_sig(entry=1.1, reason="BOS + FVG")
        status, _ = await bot._review_signal("EUR/USD", sig, chase_frame())
        self.assertEqual(status, "ok")
        self.assertIn("⚠", sig.reason)
        self.assertTrue(sig.reason.startswith("BOS + FVG"))


# --------------------------------------------------------------------------------------
# Foyda ehtimoli
# --------------------------------------------------------------------------------------
class BasicFormulaTests(unittest.TestCase):
    def test_breakeven_win_rate(self):
        self.assertAlmostEqual(pp.breakeven_win_rate(1.5), 0.4)
        self.assertAlmostEqual(pp.breakeven_win_rate(1.0), 0.5)
        self.assertAlmostEqual(pp.breakeven_win_rate(2.0, 1.0), 1 / 3)

    def test_breakeven_rejects_bad_input(self):
        for bad in (0.0, -1.0, float("nan")):
            with self.assertRaises(ValueError):
                pp.breakeven_win_rate(bad)

    def test_expectancy(self):
        self.assertAlmostEqual(pp.expectancy_r(0.4, 1.5), 0.0)
        self.assertAlmostEqual(pp.expectancy_r(0.5, 1.5), 0.25)
        self.assertAlmostEqual(pp.expectancy_r(0.3, 1.5), -0.25)

    def test_wilson_interval(self):
        lo, hi = pp.wilson_interval(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3)
        self.assertAlmostEqual(hi, 0.5962, places=3)

    def test_wilson_edges(self):
        self.assertEqual(pp.wilson_interval(0, 0), (0.0, 1.0))
        lo, hi = pp.wilson_interval(10, 10)
        self.assertLess(lo, 1.0)
        self.assertEqual(hi, 1.0)
        lo, hi = pp.wilson_interval(0, 10)
        self.assertEqual(lo, 0.0)

    def test_wilson_clamps_wins(self):
        self.assertEqual(pp.wilson_interval(20, 10), pp.wilson_interval(10, 10))


class ProbProfitTests(unittest.TestCase):
    def test_single_trade(self):
        self.assertAlmostEqual(pp.prob_profit(1, 0.4, 1.5), 0.4)

    def test_two_trades_exact(self):
        # W=1.5, L=1: 2 g'alaba=+3, 1 g'alaba=+0.5, 0 g'alaba=-2 -> foyda P(k>=1)
        p = 0.4
        self.assertAlmostEqual(pp.prob_profit(2, p, 1.5), 1 - (1 - p) ** 2)

    def test_exact_breakeven_is_not_profit(self):
        """Natija aynan 0 (1 g'alaba + 1 zarar, W=L) foyda hisoblanmaydi."""
        self.assertAlmostEqual(pp.prob_profit(2, 0.5, 1.0), 0.25)
        self.assertAlmostEqual(pp.prob_profit(4, 0.5, 1.0), 5 / 16)

    def test_hundred_trades_at_breakeven_is_below_a_coin_flip(self):
        value = pp.prob_profit(100, 0.40, 1.5)
        self.assertGreater(value, 0.35)
        self.assertLess(value, 0.55)

    def test_more_trades_amplify_a_positive_edge(self):
        short = pp.prob_profit(20, 0.5, 1.5)
        long = pp.prob_profit(200, 0.5, 1.5)
        self.assertGreater(long, short)
        self.assertGreater(long, 0.9)

    def test_more_trades_amplify_a_negative_edge(self):
        self.assertLess(pp.prob_profit(300, 0.35, 1.5), pp.prob_profit(20, 0.35, 1.5))

    def test_costs_reduce_the_probability(self):
        self.assertLess(
            pp.prob_profit(100, 0.45, 1.5, cost_r=0.1), pp.prob_profit(100, 0.45, 1.5)
        )

    def test_certain_outcomes(self):
        self.assertEqual(pp.prob_profit(50, 1.0, 1.5), 1.0)
        self.assertEqual(pp.prob_profit(50, 0.0, 1.5), 0.0)

    def test_bad_input(self):
        for args in ((0, 0.5, 1.5), (10, 1.5, 1.5), (10, -0.1, 1.5), (10, 0.5, 0.0)):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    pp.prob_profit(*args)

    def test_large_n_does_not_overflow(self):
        value = pp.prob_profit(2000, 0.5, 1.5)
        self.assertGreater(value, 0.99)
        self.assertLessEqual(value, 1.0)


class BootstrapTests(unittest.TestCase):
    def test_is_deterministic_with_a_seed(self):
        r = [1.5, -1.0, -1.0, 1.5, -1.0, 1.5, 1.5, -1.0, -1.0, 1.5] * 5
        a = pp.bootstrap_summary(r, iterations=500, seed=1)
        b = pp.bootstrap_summary(r, iterations=500, seed=1)
        self.assertEqual(a, b)

    def test_all_wins_is_certain(self):
        out = pp.bootstrap_summary([1.0] * 20, iterations=300, seed=1)
        self.assertEqual(out["prob_positive"], 1.0)
        self.assertAlmostEqual(out["mean_r"], 1.0)

    def test_all_losses_is_impossible(self):
        out = pp.bootstrap_summary([-1.0] * 20, iterations=300, seed=1)
        self.assertEqual(out["prob_positive"], 0.0)

    def test_ci_contains_the_mean(self):
        r = [1.5] * 12 + [-1.0] * 18
        out = pp.bootstrap_summary(r, iterations=1000, seed=3)
        self.assertLessEqual(out["ci_low"], out["mean_r"])
        self.assertGreaterEqual(out["ci_high"], out["mean_r"])

    def test_small_samples_have_wide_intervals(self):
        small = pp.bootstrap_summary(
            [1.5, -1.0, 1.5, -1.0, -1.0], iterations=800, seed=2
        )
        big = pp.bootstrap_summary(
            [1.5, -1.0, 1.5, -1.0, -1.0] * 20, iterations=800, seed=2
        )
        self.assertGreater(
            small["ci_high"] - small["ci_low"], big["ci_high"] - big["ci_low"]
        )

    def test_empty_sample(self):
        out = pp.bootstrap_summary([], iterations=100, seed=1)
        self.assertEqual(out["n"], 0)
        self.assertIsNone(out["prob_positive"])

    def test_non_finite_values_are_dropped(self):
        out = pp.bootstrap_summary(
            [1.0, float("nan"), -1.0, None, "x"], iterations=100, seed=1
        )
        self.assertEqual(out["n"], 2)


class SimulationTests(unittest.TestCase):
    def test_positive_edge_mostly_ends_in_profit(self):
        r = [1.5] * 6 + [-1.0] * 4  # kutilma +0.5R
        out = pp.simulate_equity(r, n_trades=100, risk_pct=1.0, trials=800, seed=5)
        self.assertGreater(out["prob_profit"], 0.9)
        self.assertGreater(out["median_return_pct"], 0)

    def test_negative_edge_mostly_ends_in_loss(self):
        r = [1.5] * 3 + [-1.0] * 7  # kutilma -0.25R
        out = pp.simulate_equity(r, n_trades=100, risk_pct=1.0, trials=800, seed=5)
        self.assertLess(out["prob_profit"], 0.2)

    def test_bigger_risk_hits_the_drawdown_limit_more_often(self):
        r = [1.5] * 4 + [-1.0] * 6
        small = pp.simulate_equity(r, 100, 1.0, trials=800, seed=9, dd_limit_pct=12.0)
        big = pp.simulate_equity(r, 100, 3.0, trials=800, seed=9, dd_limit_pct=12.0)
        self.assertGreater(big["prob_dd_limit"], small["prob_dd_limit"])

    def test_is_deterministic(self):
        r = [1.5, -1.0, -1.0, 1.5]
        a = pp.simulate_equity(r, 50, 2.0, trials=300, seed=11)
        self.assertEqual(a, pp.simulate_equity(r, 50, 2.0, trials=300, seed=11))

    def test_percentiles_are_ordered(self):
        r = [1.5, -1.0, -1.0, 1.5, -1.0]
        out = pp.simulate_equity(r, 60, 2.0, trials=500, seed=4)
        self.assertLessEqual(out["p05_return_pct"], out["median_return_pct"])
        self.assertLessEqual(out["median_return_pct"], out["p95_return_pct"])

    def test_probabilities_are_in_range(self):
        out = pp.simulate_equity([1.0, -1.0], 40, 2.0, trials=300, seed=2)
        for key in ("prob_profit", "prob_dd_limit"):
            self.assertGreaterEqual(out[key], 0.0)
            self.assertLessEqual(out[key], 1.0)

    def test_bad_input(self):
        for kwargs in (
            dict(r_values=[], n_trades=10, risk_pct=1.0),
            dict(r_values=[1.0], n_trades=0, risk_pct=1.0),
            dict(r_values=[1.0], n_trades=10, risk_pct=0.0),
            dict(r_values=[1.0], n_trades=10, risk_pct=150.0),
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    pp.simulate_equity(trials=10, **kwargs)

    def test_ruin_stops_the_path(self):
        out = pp.simulate_equity([-1.0], 10, 60.0, trials=50, seed=1, dd_limit_pct=12.0)
        self.assertEqual(out["prob_profit"], 0.0)
        self.assertEqual(out["prob_dd_limit"], 1.0)


class AssessTests(unittest.TestCase):
    def test_small_sample_is_flagged_unreliable(self):
        out = pp.assess(
            [1.5, -1.0, 1.5, -1.0, -1.0],
            n_future=50,
            risk_pct=1.0,
            seed=1,
            iterations=300,
            trials=300,
        )
        self.assertEqual(out["level"], "yetarli emas")
        self.assertIn("30", out["note"])

    def test_report_fields(self):
        r = [1.5] * 25 + [-1.0] * 25
        out = pp.assess(
            r, n_future=100, risk_pct=1.0, seed=1, iterations=400, trials=400
        )
        for key in (
            "n",
            "wins",
            "win_rate",
            "win_rate_ci",
            "avg_win_r",
            "avg_loss_r",
            "expectancy_r",
            "breakeven_win_rate",
            "bootstrap",
            "simulation",
            "prob_profit_binomial",
            "level",
            "note",
        ):
            self.assertIn(key, out)
        self.assertEqual(out["n"], 50)
        self.assertAlmostEqual(out["win_rate"], 0.5)
        self.assertAlmostEqual(out["expectancy_r"], 0.25)
        self.assertAlmostEqual(out["breakeven_win_rate"], 0.4)

    def test_strong_sample_is_rated_high(self):
        r = ([1.5] * 6 + [-1.0] * 4) * 20
        out = pp.assess(
            r, n_future=100, risk_pct=1.0, seed=1, iterations=800, trials=400
        )
        self.assertEqual(out["level"], "yuqori")

    def test_losing_sample_is_rated_low(self):
        r = ([1.5] * 3 + [-1.0] * 7) * 12
        out = pp.assess(
            r, n_future=100, risk_pct=1.0, seed=1, iterations=800, trials=400
        )
        self.assertEqual(out["level"], "past")

    def test_no_losses_does_not_crash(self):
        out = pp.assess(
            [1.0] * 40, n_future=20, risk_pct=1.0, seed=1, iterations=100, trials=100
        )
        self.assertIsNone(out["avg_loss_r"])
        self.assertEqual(out["prob_profit_binomial"], 1.0)
        self.assertEqual(out["simulation"]["prob_profit"], 1.0)

    def test_empty_sample(self):
        out = pp.assess([], n_future=20, risk_pct=1.0)
        self.assertEqual(out["n"], 0)
        self.assertEqual(out["level"], "yetarli emas")

    def test_format_text_mentions_the_honest_limits(self):
        r = [1.5] * 6 + [-1.0] * 4
        text = pp.format_text(
            pp.assess(
                r * 3, n_future=50, risk_pct=1.0, seed=1, iterations=200, trials=200
            )
        )
        self.assertIn("kafolat", text)
        self.assertIn("win-rate", text.lower())


class ScenarioTableTests(unittest.TestCase):
    def test_table_shape_and_monotonicity(self):
        table = pp.scenario_table(
            rr=1.5, win_rates=(0.35, 0.40, 0.50), n_trades=(30, 100)
        )
        self.assertEqual(len(table), 3)
        row = table[0]
        self.assertIn("win_rate", row)
        self.assertIn("expectancy_r", row)
        self.assertIn("prob_profit", row)
        self.assertLess(table[0]["prob_profit"][100], table[2]["prob_profit"][100])

    def test_breakeven_row_has_zero_expectancy(self):
        (row,) = pp.scenario_table(rr=1.5, win_rates=(0.4,), n_trades=(50,))
        self.assertAlmostEqual(row["expectancy_r"], 0.0)


class JournalValuesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="titan_pp_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.journal = sj.ShadowJournal(os.path.join(self.tmp, "j.db"))
        self.t0 = utc(9)

    def add(self, verdict, entry, sl, tp1, exit_price, slot):
        """slot - soat raqami: bir soat ichidagi bir xil setup takror yozilmaydi."""
        row = self.journal.record_signal(
            symbol="EUR/USD",
            direction="buy",
            timeframe="15m",
            entry=entry,
            sl=sl,
            tp1=tp1,
            tp2=None,
            ai_verdict=verdict,
            quality_score=80.0,
            session="London",
            now=self.t0 + timedelta(hours=slot),
        )
        sig_id = row["id"] if isinstance(row, dict) else row
        if exit_price is not None:
            self.journal.close_signal(sig_id, exit_price)
        return sig_id

    def test_closed_values_are_returned_in_time_order(self):
        self.add("APPROVE", 1.1000, 1.0900, 1.1150, 1.1150, 0)  # WIN +1.5
        self.add("APPROVE", 1.1000, 1.0900, 1.1150, 1.0900, 1)  # LOSS -1.0
        self.add("REJECT", 1.1000, 1.0900, 1.1150, 1.0900, 2)  # LOSS -1.0
        self.add("APPROVE", 1.1000, 1.0900, 1.1150, None, 3)  # OPEN
        self.assertEqual(self.journal.closed_r_values("APPROVE"), [1.5, -1.0])
        self.assertEqual(self.journal.closed_r_values("REJECT"), [-1.0])
        self.assertEqual(self.journal.closed_r_values(), [1.5, -1.0, -1.0])

    def test_since_filter(self):
        self.add("APPROVE", 1.1000, 1.0900, 1.1150, 1.1150, 0)
        self.add("APPROVE", 1.1000, 1.0900, 1.1150, 1.0900, 2)
        got = self.journal.closed_r_values(
            "APPROVE", since=self.t0 + timedelta(hours=1)
        )
        self.assertEqual(got, [-1.0])

    def test_empty_journal(self):
        self.assertEqual(self.journal.closed_r_values("APPROVE"), [])


class ProfitProbabilityScriptTests(JournalValuesTests):
    def run_script(self, *args):
        from scripts import profit_probability as script

        out = tempfile.NamedTemporaryFile("w+", delete=False, suffix=".txt")
        self.addCleanup(os.unlink, out.name)
        with mock.patch("builtins.print") as fake_print:
            code = script.main(["--db", os.path.join(self.tmp, "j.db"), *args])
        text = "\n".join(str(c.args[0]) for c in fake_print.call_args_list if c.args)
        out.close()
        return code, text

    def test_report_from_the_journal(self):
        for i in range(12):
            self.add("APPROVE", 1.1, 1.09, 1.115, 1.115 if i % 2 == 0 else 1.09, i)
        code, text = self.run_script(
            "--verdict", "APPROVE", "--trials", "200", "--iterations", "200"
        )
        self.assertEqual(code, 0)
        self.assertIn("12", text)
        self.assertIn("yetarli emas", text)

    def test_empty_journal_is_reported_honestly(self):
        code, text = self.run_script("--verdict", "APPROVE")
        self.assertEqual(code, 0)
        self.assertIn("yetarli emas", text)

    def test_scenario_table_flag(self):
        code, text = self.run_script("--scenario", "--rr", "1.5")
        self.assertEqual(code, 0)
        self.assertIn("40.0", text)

    def test_bad_arguments_are_rejected(self):
        from scripts import profit_probability as script

        with self.assertRaises(SystemExit):
            script.main(["--risk-pct", "0"])
        with self.assertRaises(SystemExit):
            script.main(["--verdict", "XYZ"])


# --------------------------------------------------------------------------------------
# v27.5 tests/test_smc_books_compliance.py ning 1:1 ko'chirmasi (izlanuvchanlik uchun)
# --------------------------------------------------------------------------------------
def _make_df(rows: int = 120, trend: str = "up") -> pd.DataFrame:
    idx = pd.date_range("2026-12-10", periods=rows, freq="15min")
    if trend == "up":
        base = np.linspace(100.0, 120.0, rows)
    else:
        base = np.linspace(120.0, 100.0, rows)
    return pd.DataFrame(
        {
            "open": base - 0.3,
            "high": base + 0.8,
            "low": base - 0.8,
            "close": base + 0.2,
        },
        index=idx,
    )


class TestSMCBooksCompliance(unittest.TestCase):
    """v27.5 dagi 5 ta test (o'zgarishsiz mantiq) + 1 ta qaror testi."""

    def test_sessions_killzone(self):
        london = ss.get_session_info(datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc))
        self.assertEqual(london["session"], "London")
        self.assertTrue(london["killzone"])
        ny = ss.get_session_info(datetime(2026, 12, 10, 13, 15, tzinfo=timezone.utc))
        self.assertEqual(ny["session"], "New York")
        self.assertTrue(ny["killzone"])
        lunch = ss.get_session_info(datetime(2026, 12, 10, 16, 30, tzinfo=timezone.utc))
        self.assertTrue(lunch["avoid"])

    def test_fibo_engulfing_targets(self):
        # 03_Fibo_Engulfing_strategiyasi.txt Misol 1: fibo0=3182.896, fibo1=3058.349
        lvls = sfp.calc_fibo_engulfing_levels("sell", 3058.349, 3182.896)
        self.assertAlmostEqual(lvls["tp1_1272"], 3024.472, places=2)
        self.assertAlmostEqual(lvls["tp2_1618"], 2981.379, places=2)

    def test_engulfing_and_order_blocks(self):
        df = _make_df(40, "up")
        df.iloc[-2, df.columns.get_loc("open")] = 119.5
        df.iloc[-2, df.columns.get_loc("close")] = 119.0
        df.iloc[-1, df.columns.get_loc("open")] = 118.9
        df.iloc[-1, df.columns.get_loc("close")] = 120.2
        self.assertTrue(sfp.detect_engulfing(df)["bullish_engulfing"])
        self.assertIsNotNone(sfp.detect_order_blocks(df)["bullish"])

    def test_psychology_guard_blocks_two_losses(self):
        ok, msg = pg.check_trading_psychology(loss_streak=2, max_consecutive_losses=2)
        self.assertFalse(ok)
        self.assertIn("2", msg)

    def test_asian_sweep(self):
        df = _make_df(30, "up")
        prev_low = df.iloc[-21:-1]["low"].min()
        df.iloc[-1, df.columns.get_loc("low")] = prev_low - 1.0
        df.iloc[-1, df.columns.get_loc("close")] = prev_low + 0.5
        self.assertTrue(ss.detect_asian_sweep(df)["swept_asian_low"])

    def test_indicator_does_not_block_by_loss_streak_argument(self):
        """QAROR: v27.5 indikatori `loss_streak>=2` da None qaytarardi. Menda
        menejer hisoblagichi faqat g'alaba bilan nollanadi: indikatorda bloklash
        doimiy qulfga olib keladi. Blok `bot._psychology_gate` da (vaqt bo'yicha
        qayta o'rnatiladigan seriya bilan), indikator esa o'zgarishsiz."""
        from tests.test_indicator_book_rules import bos_buy_rows, padded

        df = padded(bos_buy_rows(), 100.0)
        base = indicator().generate_signal(df, "XAU/USD", loss_streak=0)
        self.assertIsNotNone(base)
        blocked_cfg = GeminiIndicator(
            {
                "smc": {"min_quality": 40.0},
                "tp": {},
                "risk": {"psychology": {"mode": "block"}},
            }
        )
        got = blocked_cfg.generate_signal(df, "XAU/USD", loss_streak=2)
        self.assertIsNotNone(got)
        self.assertEqual(got.direction, base.direction)


if __name__ == "__main__":
    unittest.main()
