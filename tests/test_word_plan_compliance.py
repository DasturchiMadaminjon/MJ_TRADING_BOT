"""Word rejasi talablari va HTML kuzatuv oynasi uchun unittest to'plami."""

import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from utils import risk_guard, risk_settings, shadow_journal  # noqa: E402


class _MemDB:
    def __init__(self, initial=None):
        self._data = dict(initial or {})

    def get_setting(self, key, default=""):
        return self._data.get(key, default)

    def set_setting(self, key, value):
        self._data[key] = str(value)


class TestWordPlanCompliance(unittest.TestCase):
    def test_risk_settings_max_pos_weekly_total(self):
        db = _MemDB()
        ok, _ = risk_settings.set_value(db, "max_pos", "2")
        self.assertTrue(ok)
        self.assertEqual(db.get_setting("mt5_max_pos_per_symbol"), "2")

        ok_frac, _ = risk_settings.set_value(db, "max_pos", "1.5")
        self.assertFalse(ok_frac)

        ok_wk, _ = risk_settings.set_value(db, "weekly_dd", "5.5")
        self.assertTrue(ok_wk)
        self.assertEqual(db.get_setting("mt5_weekly_dd_pct"), "5.5")

        ok_tot, _ = risk_settings.set_value(db, "total_dd", "10")
        self.assertTrue(ok_tot)
        self.assertEqual(db.get_setting("mt5_total_dd_pct"), "10.0")

    def test_weekly_loss_and_total_drawdown_kill_switch(self):
        # Haftalik limit 6% (baza $1000 -> byudjet $60)
        ok, rem, _ = risk_guard.weekly_loss_check(-30.0, 1000.0, 6.0, new_risk_usd=20.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(rem, 30.0)

        # $30 zarar + $35 yangi risk > $60 -> bloklanadi
        ok2, _rem2, msg2 = risk_guard.weekly_loss_check(-30.0, 1000.0, 6.0, new_risk_usd=35.0)
        self.assertFalse(ok2)
        self.assertIn("Haftalik zarar limiti", msg2)

        # Umumiy Drawdown 12%: pik $1000, joriy $880 -> -12.0% -> kill-switch
        ok3, dd3, msg3 = risk_guard.total_drawdown_check(1000.0, 880.0, 12.0)
        self.assertFalse(ok3)
        self.assertAlmostEqual(dd3, 12.0)
        self.assertIn("Kill-Switch", msg3)

        # Pik $1000, joriy $920 -> -8.0% -> ruxsat
        ok4, dd4, _ = risk_guard.total_drawdown_check(1000.0, 920.0, 12.0)
        self.assertTrue(ok4)
        self.assertAlmostEqual(dd4, 8.0)

    def test_shadow_journal_r_expectancy_and_pf(self):
        with tempfile.TemporaryDirectory() as tmp:
            jpath = os.path.join(tmp, "shadow.jsonl")
            # 3 ta bitim: 2 WIN (+2R, +2R), 1 LOSS (-1R) => p=2/3, W=2, L=1 => E = 1.0R, PF = 4.0
            e1 = shadow_journal.record_signal(
                "XAU/USD", "BUY", "15m", 2000.0, 1990.0, 2020.0,
                ai_verdict="APPROVE", quality_score=85.0, journal_path=jpath,
            )
            e2 = shadow_journal.record_signal(
                "EUR/USD", "SELL", "15m", 1.1000, 1.1050, 1.0900,
                ai_verdict="APPROVE", quality_score=80.0, journal_path=jpath,
            )
            e3 = shadow_journal.record_signal(
                "BTC/USDT", "BUY", "15m", 50000.0, 49000.0, 52000.0,
                ai_verdict="REJECT", quality_score=76.0, journal_path=jpath,
            )
            self.assertTrue(shadow_journal.update_entry_outcome(e1["id"], "WIN", exit_price=2020.0, journal_path=jpath))
            self.assertTrue(shadow_journal.update_entry_outcome(e2["id"], "WIN", exit_price=1.0900, journal_path=jpath))
            self.assertTrue(shadow_journal.update_entry_outcome(e3["id"], "LOSS", exit_price=49000.0, journal_path=jpath))

            entries = shadow_journal.load_entries(jpath)
            summary = shadow_journal.summarize_journal(entries)
            self.assertEqual(summary["ALL"]["closed_count"], 3)
            self.assertAlmostEqual(summary["ALL"]["expectancy_r"], 1.0, places=3)
            self.assertAlmostEqual(summary["ALL"]["profit_factor"], 4.0, places=3)
            self.assertEqual(summary["APPROVE"]["wins"], 2)
            self.assertEqual(summary["REJECT"]["losses"], 1)

            csv_out = shadow_journal.export_weekly_csv(entries, os.path.join(tmp, "report.csv"))
            self.assertTrue(Path(csv_out).exists())

    def test_telegram_check_duplicates_wired(self):
        tg_text = Path(os.path.join(ROOT, "utils", "telegram.py")).read_text(encoding="utf-8")
        self.assertIn("check_duplicates=True", tg_text)
        self.assertIn("mt5_max_pos:", tg_text)

    def test_dashboard_api_and_auth(self):
        try:
            from utils.dashboard import create_app
        except ImportError:
            self.skipTest("Flask o'rnatilmagan")

        os.environ["DASHBOARD_PASSWORD"] = "TestSecret123!"
        state = {
            "symbols": {
                "XAU/USD": {
                    "price": 2650.5,
                    "change": 0.4,
                    "chart_url": "/api/chart/XAU_USD?t=1",
                    "ai_reason": "Bullish FVG + OTE",
                    "ai_verdict": "APPROVE",
                    "smc_summary": {"direction": "BUY", "quality": 88},
                    "last_analysis_time": "2026-12-12 10:00 UTC",
                }
            },
            "terminal": {},
            "signals_log": [],
            "last_ai_report": "",
            "ai_requests": [],
            "panic_request": False,
        }
        app = create_app(state, {"symbols": ["XAU/USD"]}, threading.Lock())
        client = app.test_client()

        # Login'siz unauth
        r_unauth = client.get("/api/symbols_data")
        self.assertEqual(r_unauth.get_json().get("err"), "unauth")

        # Login bilan / va /api/symbols_data
        client.post("/login", data={"password": "TestSecret123!"}, follow_redirects=False)
        r_index = client.get("/")
        self.assertEqual(r_index.status_code, 200)
        r_data = client.get("/api/symbols_data").get_json()
        self.assertEqual(r_data["symbols"]["XAU/USD"]["chart_url"], "/api/chart/XAU_USD?t=1")
        self.assertEqual(r_data["symbols"]["XAU/USD"]["ai_reason"], "Bullish FVG + OTE")


if __name__ == "__main__":
    unittest.main()
