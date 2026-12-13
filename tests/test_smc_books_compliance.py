import unittest
from datetime import datetime, timezone
import numpy as np
import pandas as pd

from core.indicator import GeminiIndicator
from utils.psychology_guard import check_trading_psychology
from utils.smc_fibo_patterns import (
    calc_fibo_engulfing_levels,
    detect_engulfing,
    detect_order_blocks,
)
from utils.smc_sessions import detect_asian_sweep, get_session_info


def _make_df(rows: int = 120, trend: str = "up") -> pd.DataFrame:
    idx = pd.date_range("2026-12-10", periods=rows, freq="15min")
    base = np.linspace(100.0, 120.0, rows) if trend == "up" else np.linspace(120.0, 100.0, rows)
    df = pd.DataFrame(
        {
            "open": base - 0.3,
            "high": base + 0.8,
            "low": base - 0.8,
            "close": base + 0.2,
        },
        index=idx,
    )
    return df


class TestSMCBooksCompliance(unittest.TestCase):
    def test_sessions_killzone(self):
        london = get_session_info(datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc))
        self.assertEqual(london["session"], "London")
        self.assertTrue(london["killzone"])

        ny = get_session_info(datetime(2026, 12, 10, 13, 15, tzinfo=timezone.utc))
        self.assertEqual(ny["session"], "New York")
        self.assertTrue(ny["killzone"])

        lunch = get_session_info(datetime(2026, 12, 10, 16, 30, tzinfo=timezone.utc))
        self.assertTrue(lunch["avoid"])

    def test_fibo_engulfing_targets(self):
        # 03_Fibo_Engulfing_strategiyasi.txt Misol 1: fibo0=3182.896, fibo1=3058.349
        lvls = calc_fibo_engulfing_levels("sell", 3058.349, 3182.896)
        self.assertAlmostEqual(lvls["tp1_1272"], 3024.472, places=2)
        self.assertAlmostEqual(lvls["tp2_1618"], 2981.379, places=2)

    def test_engulfing_and_order_blocks(self):
        df = _make_df(40, "up")
        df.iloc[-2, df.columns.get_loc("open")] = 119.5
        df.iloc[-2, df.columns.get_loc("close")] = 119.0
        df.iloc[-1, df.columns.get_loc("open")] = 118.9
        df.iloc[-1, df.columns.get_loc("close")] = 120.2
        res = detect_engulfing(df)
        self.assertTrue(res["bullish_engulfing"])

        obs = detect_order_blocks(df)
        self.assertIsNotNone(obs["bullish"])

    def test_psychology_guard_blocks_two_losses(self):
        ok, msg = check_trading_psychology(loss_streak=2, max_consecutive_losses=2)
        self.assertFalse(ok)
        self.assertIn("2", msg)

        ind = GeminiIndicator({"smc": {"min_quality": 40.0}})
        df = _make_df(120, "up")
        self.assertIsNone(ind.generate_signal(df, "XAU/USD", loss_streak=2))

    def test_asian_sweep(self):
        df = _make_df(30, "up")
        prev_low = df.iloc[-21:-1]["low"].min()
        df.iloc[-1, df.columns.get_loc("low")] = prev_low - 1.0
        df.iloc[-1, df.columns.get_loc("close")] = prev_low + 0.5
        sweep = detect_asian_sweep(df)
        self.assertTrue(sweep["swept_asian_low"])


if __name__ == "__main__":
    unittest.main()
