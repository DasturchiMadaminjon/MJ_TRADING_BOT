"""D4 to'lqini: v27.6 dagi, daraxtda yo'q funksiyalarni ko'chirish.

Qamrov:
  * utils/risk_guard.py       - v27.6 shartnomasi: weekly_loss_check(pnl, baza, limit,
                                new_risk) va total_drawdown_check(pik, equity, limit);
                                eski (D2) mantiq: weekly_loss_status /
                                total_drawdown_status;
  * utils/risk_settings.py    - `max_pos` taxallusi;
  * utils/shadow_jsonl.py     - v27.6 JSONL soya jurnali (record_signal, load_entries,
                                update_entry_outcome, summarize_journal, ...);
  * scripts/weekly_report.py  - --journal / --csv;
  * utils/mt5_client.py       - set_kill_switch_notifier, _notify_kill_switch;
  * utils/telegram.py         - Haftalik Limit / Umumiy DD tugmalari, mt5_wk_dd:,
                                mt5_tot_dd:, mt5_max_pos:, Risk Status, bildirgich;
  * utils/dashboard.py        - /api/chart/<sym_key>;
  * bot.py                    - _sanitize_sym, _update_symbol_dashboard, AI natijasi
                                dashboard kartasiga;
  * core/indicator.py         - mplfinance ixtiyoriy.

``python -m unittest tests.test_d4_v276_port``.
"""

import asyncio
import contextlib
import io
import json
import os
import threading
import unittest
from types import SimpleNamespace as NS
from unittest import mock

import pandas as pd

from core import indicator as indicator_module
from utils import chart_store, dashboard, risk_guard, risk_settings
from utils import shadow_journal as sj
from utils import shadow_jsonl as sjl
from tests.test_word_plan_compliance import (
    FakeMt5Facade,
    FakeSession,
    MT5Case,
    TelegramCase,
    TempDirCase,
)

try:  # bot.py to'liq loyihani talab qiladi
    from tests.test_word_plan_compliance import (
        PNG_BYTES,
        BotCase,
        BotSig,
        bot_df,
    )
except Exception:  # pragma: no cover
    BotCase = None
    PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class MemDB:
    """get_setting/set_setting beradigan eng oddiy DB."""

    def __init__(self, **data):
        self.data = {k: str(v) for k, v in data.items()}

    def get_setting(self, key, default=""):
        return self.data.get(key, default)

    def set_setting(self, key, value):
        self.data[key] = str(value)


# ======================================================================================
# 1. risk_guard: v27.6 shartnomasi
# ======================================================================================
class WeeklyLossCheckContractTests(unittest.TestCase):
    """weekly_loss_check(week_pnl_usd, week_base, limit_pct, new_risk_usd=0.0)."""

    def test_new_trade_inside_the_budget_is_allowed(self):
        ok, remaining, why = risk_guard.weekly_loss_check(
            -30.0, 1000.0, 6.0, new_risk_usd=20.0
        )
        self.assertTrue(ok)
        self.assertAlmostEqual(remaining, 30.0)  # byudjet 60 - zarar 30
        self.assertEqual(why, "OK")

    def test_new_trade_over_the_budget_is_blocked_with_a_clear_message(self):
        ok, remaining, why = risk_guard.weekly_loss_check(
            -30.0, 1000.0, 6.0, new_risk_usd=35.0
        )
        self.assertFalse(ok)
        self.assertAlmostEqual(remaining, 30.0)
        self.assertIn("Haftalik zarar limiti", why)
        self.assertIn("6", why)

    def test_budget_already_spent_blocks_even_a_zero_risk_probe(self):
        ok, remaining, _ = risk_guard.weekly_loss_check(-60.0, 1000.0, 6.0)
        self.assertFalse(ok)
        self.assertEqual(remaining, 0.0)

    def test_profit_week_does_not_enlarge_the_budget(self):
        ok, remaining, _ = risk_guard.weekly_loss_check(
            50.0, 1000.0, 6.0, new_risk_usd=61.0
        )
        self.assertFalse(ok)  # foyda byudjetni 60 dan oshirmaydi
        self.assertAlmostEqual(remaining, 60.0)

    def test_zero_or_negative_limit_switches_the_check_off(self):
        for limit in (0, 0.0, -1):
            self.assertEqual(
                risk_guard.weekly_loss_check(-500.0, 1000.0, limit, 99.0),
                (True, 0.0, "OK"),
            )

    def test_missing_base_blocks(self):
        for base in (0, -5.0):
            ok, _, why = risk_guard.weekly_loss_check(-1.0, base, 6.0)
            self.assertFalse(ok)
            self.assertIn("baza", why.lower())

    def test_garbage_numbers_fail_closed(self):
        nan = float("nan")
        for args in (
            (nan, 1000.0, 6.0, 1.0),
            (-1.0, nan, 6.0, 1.0),
            (-1.0, 1000.0, nan, 1.0),
            (-1.0, 1000.0, 6.0, nan),
            ("abc", 1000.0, 6.0, 1.0),
            (None, 1000.0, 6.0, 1.0),
        ):
            ok, _, _ = risk_guard.weekly_loss_check(*args)
            self.assertFalse(ok, args)


class TotalDrawdownCheckContractTests(unittest.TestCase):
    """total_drawdown_check(peak_equity, current_equity, limit_pct)."""

    def test_drawdown_at_the_limit_triggers_the_kill_switch(self):
        ok, dd, why = risk_guard.total_drawdown_check(1000.0, 880.0, 12.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(dd, 12.0)
        self.assertIn("Kill-Switch", why)

    def test_drawdown_below_the_limit_is_allowed(self):
        ok, dd, why = risk_guard.total_drawdown_check(1000.0, 920.0, 12.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(dd, 8.0)
        self.assertEqual(why, "OK")

    def test_new_equity_high_is_no_drawdown(self):
        self.assertEqual(
            risk_guard.total_drawdown_check(1000.0, 1100.0, 12.0), (True, 0.0, "OK")
        )

    def test_disabled_limit_and_unknown_peak_never_block(self):
        self.assertEqual(
            risk_guard.total_drawdown_check(1000.0, 1.0, 0.0), (True, 0.0, "OK")
        )
        self.assertEqual(
            risk_guard.total_drawdown_check(0.0, 500.0, 12.0), (True, 0.0, "OK")
        )

    def test_garbage_equity_or_peak_fails_closed(self):
        nan = float("nan")
        for peak, equity in ((nan, 900.0), (1000.0, nan), (1000.0, None), ("x", 5.0)):
            ok, _, _ = risk_guard.total_drawdown_check(peak, equity, 12.0)
            self.assertFalse(ok, (peak, equity))


class StatusFunctionsKeepTheD2LogicTests(unittest.TestCase):
    """MT5Client ishlatadigan (hisob bo'yicha) mantiq yangi nomlar ostida."""

    def test_weekly_loss_status_uses_closed_plus_floating(self):
        ok, pct, why = risk_guard.weekly_loss_status(-40.0, -20.0, 1000.0, 6.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(pct, 6.0)
        self.assertIn("Haftalik zarar limiti", why)

    def test_total_drawdown_status_returns_the_new_peak(self):
        ok, dd, peak, why = risk_guard.total_drawdown_status(880.0, 1000.0, 12.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(dd, 12.0)
        self.assertEqual(peak, 1000.0)
        self.assertIn("kill-switch", why.lower())

    def test_old_names_are_the_v276_contract_now(self):
        self.assertIsNot(risk_guard.weekly_loss_check, risk_guard.weekly_loss_status)
        self.assertIsNot(
            risk_guard.total_drawdown_check, risk_guard.total_drawdown_status
        )


# ======================================================================================
# 2. risk_settings: `max_pos` taxallusi
# ======================================================================================
class MaxPosAliasTests(unittest.TestCase):
    def test_alias_saves_to_the_canonical_key(self):
        db = MemDB()
        ok, _ = risk_settings.set_value(db, "max_pos", "2")
        self.assertTrue(ok)
        self.assertEqual(db.get_setting("mt5_max_pos_per_symbol"), "2")

    def test_alias_keeps_every_validation(self):
        db = MemDB()
        for bad in ("1.5", "21", "-1", "abc", "nan", ""):
            ok, _ = risk_settings.set_value(db, "max_pos", bad)
            self.assertFalse(ok, bad)
        self.assertEqual(db.data, {})

    def test_zero_means_unlimited_through_the_alias(self):
        db = MemDB()
        self.assertTrue(risk_settings.set_value(db, "max_pos", "0")[0])
        self.assertEqual(db.get_setting("mt5_max_pos_per_symbol"), "0")

    def test_alias_is_not_listed_twice(self):
        self.assertNotIn("max_pos", risk_settings.KEYS)
        self.assertNotIn("max_pos", risk_settings.get_all(MemDB()))
        self.assertEqual(risk_settings.render(MemDB()).count("max_pos_per_symbol"), 1)

    def test_weekly_and_total_values_as_in_v276(self):
        db = MemDB()
        self.assertTrue(risk_settings.set_value(db, "weekly_dd", "5.5")[0])
        self.assertEqual(db.get_setting("mt5_weekly_dd_pct"), "5.5")
        self.assertTrue(risk_settings.set_value(db, "total_dd", "10")[0])
        self.assertEqual(db.get_setting("mt5_total_dd_pct"), "10.0")

    def test_cli_accepts_the_alias(self):
        db = MemDB()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = risk_settings.main(["max_pos", "3"], db)
        self.assertEqual(code, 0, err.getvalue())
        self.assertEqual(db.get_setting("mt5_max_pos_per_symbol"), "3")

    def test_unknown_alias_is_still_rejected(self):
        ok, msg = risk_settings.set_value(MemDB(), "max_posx", "2")
        self.assertFalse(ok)
        self.assertIn("max_pos_per_symbol", msg)


# ======================================================================================
# 3. utils/shadow_jsonl.py: v27.6 JSONL soya jurnali
# ======================================================================================
class ShadowJsonlTests(TempDirCase):
    def jp(self):
        return self.path("shadow.jsonl")

    def rec(self, **over):
        kw = dict(
            symbol="XAU/USD",
            direction="BUY",
            timeframe="15m",
            entry=2000.0,
            sl=1990.0,
            tp1=2020.0,
            ai_verdict="APPROVE",
            quality_score=85.0,
            journal_path=self.jp(),
        )
        kw.update(over)
        return sjl.record_signal(**kw)

    # ---- compute_r_multiple ----
    def test_r_multiple_for_buy_and_sell(self):
        self.assertEqual(sjl.compute_r_multiple("BUY", 2000, 1990, 2020), 2.0)
        self.assertEqual(sjl.compute_r_multiple("buy", 2000, 1990, 1990), -1.0)
        self.assertEqual(sjl.compute_r_multiple("SELL", 1.1, 1.105, 1.09), 2.0)
        self.assertEqual(sjl.compute_r_multiple("SELL", 1.1, 1.105, 1.105), -1.0)

    def test_r_multiple_zero_risk_or_garbage_is_zero(self):
        self.assertEqual(sjl.compute_r_multiple("BUY", 100, 100, 110), 0.0)
        self.assertEqual(sjl.compute_r_multiple("BUY", float("nan"), 99, 110), 0.0)
        self.assertEqual(sjl.compute_r_multiple("BUY", 100, 99, float("inf")), 0.0)

    # ---- _normalize_verdict ----
    def test_verdict_normalisation(self):
        n = sjl._normalize_verdict
        for raw in ("approve", "APPROVED", " ok ", "Approve"):
            self.assertEqual(n(raw), "APPROVE", raw)
        for raw in ("reject", "REJECTED"):
            self.assertEqual(n(raw), "REJECT", raw)
        for raw in (None, "", "kutilmoqda", 5):
            self.assertEqual(n(raw), "NO_AI", raw)

    # ---- record_signal / load_entries ----
    def test_record_signal_appends_one_json_line_per_signal(self):
        a = self.rec()
        b = self.rec(symbol="EUR/USD", direction="sell", ai_verdict="rejected")
        with open(self.jp(), encoding="utf-8") as fh:
            lines = [json.loads(x) for x in fh.read().splitlines()]
        self.assertEqual([x["id"] for x in lines], [a["id"], b["id"]])
        self.assertEqual(len(a["id"]), 12)
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(b["direction"], "SELL")
        self.assertEqual(b["ai_verdict"], "REJECT")
        self.assertEqual(a["status"], "OPEN")
        self.assertIsNone(a["result_r"])
        self.assertIsNone(a["closed_at_utc"])
        self.assertEqual(a["expected_entry"], 2000.0)  # berilmasa = entry
        self.assertTrue(a["timestamp_utc"].endswith("+00:00"))

    def test_record_signal_creates_the_folder_and_keeps_optional_fields(self):
        path = os.path.join(self.tmp, "nested", "dir", "j.jsonl")
        rec = sjl.record_signal(
            "BTC/USDT", "BUY", "1h", 50000, 49000, 52000, tp2=54000,
            session="London", expected_entry=50010, actual_fill=50020,
            slippage_pips=1.5, journal_path=path, timestamp_utc="2026-12-10T08:00:00",
        )  # fmt: skip
        self.assertEqual(rec["tp2"], 54000.0)
        self.assertEqual(rec["session"], "London")
        self.assertEqual(rec["actual_fill"], 50020.0)
        self.assertEqual(rec["slippage_pips"], 1.5)
        self.assertEqual(rec["timestamp_utc"], "2026-12-10T08:00:00")
        self.assertEqual(len(sjl.load_entries(path)), 1)

    def test_record_signal_rejects_garbage_prices(self):
        for field in ("entry", "sl", "tp1"):
            for bad in (float("nan"), float("inf"), "abc", None):
                with self.assertRaises(ValueError, msg=f"{field}={bad!r}"):
                    self.rec(**{field: bad})
        self.assertEqual(sjl.load_entries(self.jp()), [])  # hech narsa yozilmadi

    def test_load_entries_skips_blank_and_corrupt_lines(self):
        self.rec()
        with open(self.jp(), "a", encoding="utf-8") as fh:
            fh.write("\n   \n{buzuq json\n")
        self.rec(symbol="EUR/USD")
        self.assertEqual([e["symbol"] for e in sjl.load_entries(self.jp())],
                         ["XAU/USD", "EUR/USD"])  # fmt: skip

    def test_load_entries_missing_file_is_empty(self):
        self.assertEqual(sjl.load_entries(self.path("yoq.jsonl")), [])

    def test_concurrent_writers_never_corrupt_the_file(self):
        def work(i):
            for k in range(10):
                self.rec(symbol=f"S{i}-{k}")

        threads = [threading.Thread(target=work, args=(i,)) for i in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        entries = sjl.load_entries(self.jp())
        self.assertEqual(len(entries), 60)
        self.assertEqual(len({e["id"] for e in entries}), 60)

    # ---- update_entry_outcome ----
    def test_update_with_exit_price_computes_r_and_closes(self):
        e = self.rec()
        self.assertTrue(
            sjl.update_entry_outcome(e["id"], "WIN", exit_price=2020.0,
                                     journal_path=self.jp())  # fmt: skip
        )
        (row,) = sjl.load_entries(self.jp())
        self.assertEqual((row["status"], row["result_r"]), ("WIN", 2.0))
        self.assertTrue(row["closed_at_utc"])

    def test_update_normalises_status_variants(self):
        ids = {s: self.rec(symbol=s)["id"] for s in ("A", "B", "C", "D")}
        for sym, status in (("A", "WIN (TP1)"), ("B", "LOSS (SL)"), ("C", "be"),
                            ("D", "expired")):  # fmt: skip
            sjl.update_entry_outcome(ids[sym], status, result_r=0.0,
                                     journal_path=self.jp())  # fmt: skip
        got = {e["symbol"]: e["status"] for e in sjl.load_entries(self.jp())}
        self.assertEqual(got, {"A": "WIN", "B": "LOSS", "C": "BE", "D": "EXPIRED"})

    def test_explicit_result_r_wins_over_exit_price(self):
        e = self.rec()
        sjl.update_entry_outcome(e["id"], "WIN", exit_price=2020.0, result_r=1.5,
                                 journal_path=self.jp())  # fmt: skip
        self.assertEqual(sjl.load_entries(self.jp())[0]["result_r"], 1.5)

    def test_update_unknown_id_or_missing_file_is_false(self):
        self.assertFalse(sjl.update_entry_outcome("x", "WIN", journal_path=self.jp()))
        self.rec()
        self.assertFalse(sjl.update_entry_outcome("nope", "WIN", result_r=1,
                                                  journal_path=self.jp()))  # fmt: skip

    def test_update_leaves_other_rows_and_no_temp_file(self):
        self.rec(symbol="A")
        b = self.rec(symbol="B")
        sjl.update_entry_outcome(b["id"], "LOSS", exit_price=1990.0,
                                 journal_path=self.jp())  # fmt: skip
        rows = {e["symbol"]: e for e in sjl.load_entries(self.jp())}
        self.assertEqual(rows["A"]["status"], "OPEN")
        self.assertEqual(rows["B"]["result_r"], -1.0)
        self.assertEqual(
            [f for f in os.listdir(self.tmp) if f != "shadow.jsonl"], []
        )  # .tmp qolmadi

    # ---- summarize ----
    def test_summarize_group_for_the_documented_example(self):
        rows = [
            {"status": "WIN", "result_r": 2.0},
            {"status": "WIN", "result_r": 2.0},
            {"status": "LOSS", "result_r": -1.0},
            {"status": "OPEN", "result_r": None},
        ]
        s = sjl.summarize_group(rows)
        self.assertEqual((s["total_signals"], s["closed_count"], s["open_count"]),
                         (4, 3, 1))  # fmt: skip
        self.assertEqual((s["wins"], s["losses"]), (2, 1))
        self.assertAlmostEqual(s["win_rate_pct"], 66.67, places=2)
        self.assertAlmostEqual(s["expectancy_r"], 1.0, places=3)
        self.assertAlmostEqual(s["profit_factor"], 4.0, places=3)
        self.assertAlmostEqual(s["net_r"], 3.0, places=3)
        self.assertAlmostEqual(s["avg_r"], 1.0, places=3)

    def test_summarize_group_drawdown_and_streak(self):
        r = [1.0, -1.0, -1.0, -1.0, 2.0, -1.0]
        s = sjl.summarize_group({"status": "LOSS" if x < 0 else "WIN", "result_r": x}
                                for x in r)  # fmt: skip
        self.assertEqual(s["max_loss_streak"], 3)
        self.assertAlmostEqual(s["max_drawdown_r"], 3.0)

    def test_summarize_group_empty_and_extreme_cases(self):
        empty = sjl.summarize_group([])
        self.assertEqual(empty["closed_count"], 0)
        self.assertEqual((empty["expectancy_r"], empty["profit_factor"]), (0.0, 0.0))
        wins = sjl.summarize_group([{"status": "WIN", "result_r": 1.0}])
        self.assertEqual(wins["profit_factor"], float("inf"))
        be = sjl.summarize_group([{"status": "BE", "result_r": 0.0}])
        self.assertEqual((be["closed_count"], be["wins"], be["losses"]), (1, 0, 0))

    def test_summarize_journal_groups_by_verdict(self):
        a = self.rec(ai_verdict="APPROVE")
        r = self.rec(ai_verdict="REJECT", symbol="B")
        n = self.rec(ai_verdict="x", symbol="C")
        sjl.update_entry_outcome(a["id"], "WIN", result_r=2, journal_path=self.jp())
        sjl.update_entry_outcome(r["id"], "LOSS", result_r=-1, journal_path=self.jp())
        s = sjl.summarize_journal(sjl.load_entries(self.jp()))
        self.assertEqual(set(s), {"ALL", "APPROVE", "REJECT"})
        self.assertEqual(s["ALL"]["total_signals"], 3)  # NO_AI ham ALL da
        self.assertEqual((s["APPROVE"]["wins"], s["REJECT"]["losses"]), (1, 1))
        self.assertEqual(n["ai_verdict"], "NO_AI")

    # ---- export_weekly_csv ----
    def test_export_writes_summary_then_every_entry(self):
        a = self.rec()
        sjl.update_entry_outcome(a["id"], "WIN", result_r=2, journal_path=self.jp())
        out = sjl.export_weekly_csv(
            sjl.load_entries(self.jp()), os.path.join(self.path("sub"), "r.csv")
        )
        with open(out, encoding="utf-8", newline="") as fh:
            text = fh.read()
        self.assertIn("group,total_signals,closed_count", text)
        self.assertIn("ALL,1,1,1,0,100.0,2.0,2.0,inf,2.0,0.0,0", text)
        self.assertIn("id,timestamp_utc,symbol,direction", text)
        self.assertIn(a["id"], text)

    def test_export_neutralises_spreadsheet_formulas(self):
        self.rec(symbol='=HYPERLINK("http://x")')
        out = sjl.export_weekly_csv(sjl.load_entries(self.jp()), self.path("r.csv"))
        with open(out, encoding="utf-8") as fh:
            text = fh.read()
        self.assertNotIn(",=HYPERLINK", text)
        self.assertIn("'=HYPERLINK", text)

    def test_shadow_journal_module_reexports_the_v276_names(self):
        for name in (
            "DEFAULT_JOURNAL_PATH", "compute_r_multiple", "record_signal",
            "load_entries", "update_entry_outcome", "summarize_group",
            "summarize_journal", "export_weekly_csv",
        ):  # fmt: skip
            self.assertTrue(hasattr(sj, name), name)
            self.assertIs(getattr(sj, name), getattr(sjl, name), name)
        self.assertTrue(
            callable(sj.ShadowJournal.record_signal)
        )  # SQLite sinfi buzilmagan
        self.assertTrue(sj.DEFAULT_JOURNAL_PATH.endswith("shadow_journal.jsonl"))


# ======================================================================================
# 4. scripts/weekly_report.py: --journal / --csv
# ======================================================================================
class WeeklyReportLegacyOptionsTests(TempDirCase):
    def run_cli(self, argv):
        from scripts import weekly_report

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = weekly_report.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_journal_option_reads_jsonl_and_writes_the_v276_csv(self):
        jp, csv_path = self.path("j.jsonl"), self.path("out.csv")
        e1 = sjl.record_signal("XAU/USD", "BUY", "15m", 2000, 1990, 2020,
                               ai_verdict="APPROVE", journal_path=jp)  # fmt: skip
        e2 = sjl.record_signal("EUR/USD", "SELL", "15m", 1.1, 1.105, 1.09,
                               ai_verdict="APPROVE", journal_path=jp)  # fmt: skip
        e3 = sjl.record_signal("BTC/USDT", "BUY", "15m", 5e4, 4.9e4, 5.2e4,
                               ai_verdict="REJECT", journal_path=jp)  # fmt: skip
        sjl.update_entry_outcome(e1["id"], "WIN", exit_price=2020, journal_path=jp)
        sjl.update_entry_outcome(e2["id"], "WIN", exit_price=1.09, journal_path=jp)
        sjl.update_entry_outcome(e3["id"], "LOSS", exit_price=4.9e4, journal_path=jp)
        code, out, err = self.run_cli(["--journal", jp, "--csv", csv_path])
        self.assertEqual(code, 0, err)
        self.assertIn("HAFTALIK SOYA REJIMI", out)
        self.assertIn("Expectancy: 1.0R", out)
        self.assertIn("PF: 4.0", out)
        for group in ("ALL", "APPROVE", "REJECT"):
            self.assertIn(f"[{group:<7}]", out)
        with open(csv_path, encoding="utf-8") as fh:
            self.assertIn("group,total_signals", fh.read())

    def test_journal_option_with_missing_file_is_a_clean_empty_report(self):
        code, out, _ = self.run_cli(
            ["--journal", self.path("yoq.jsonl"), "--csv", self.path("o.csv")]
        )
        self.assertEqual(code, 0)
        self.assertIn("Signallar: 0", out)
        self.assertTrue(os.path.exists(self.path("o.csv")))

    def test_csv_is_an_alias_of_out_for_the_sqlite_journal(self):
        db, csv_path = self.path("s.db"), self.path("x.csv")
        sj.ShadowJournal(db)  # bo'sh jurnal yaratiladi
        code, _, err = self.run_cli(["--db", db, "--csv", csv_path, "--no-print"])
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.exists(csv_path))

    def test_default_behaviour_is_unchanged(self):
        db, out_csv = self.path("s.db"), self.path("d.csv")
        sj.ShadowJournal(db)
        code, out, _ = self.run_cli(["--db", db, "--out", out_csv])
        self.assertEqual(code, 0)
        self.assertIn(f"CSV: {out_csv}", out)


# ======================================================================================
# 5. MT5Client: set_kill_switch_notifier / _notify_kill_switch
# ======================================================================================
class KillSwitchNotifierTests(MT5Case):
    def collect(self, client, result=True):
        got = []

        def notifier(text):
            got.append(text)
            return result

        client.set_kill_switch_notifier(notifier)
        return got

    def test_notifier_gets_the_alert_and_the_queue_stays_empty(self):
        client = self.make_client()
        got = self.collect(client)
        client._notify_kill_switch("weekly", "Haftalik limit oshdi")
        self.assertEqual(len(got), 1)
        self.assertIn("KILL-SWITCH (WEEKLY)", got[0])
        self.assertIn("Haftalik limit oshdi", got[0])
        self.assertEqual(client.drain_alerts(), [])

    def test_same_period_is_sent_once_and_kinds_are_independent(self):
        client = self.make_client()
        got = self.collect(client)
        client._notify_kill_switch("weekly", "a")
        client._notify_kill_switch("weekly", "a")
        client._notify_kill_switch("total", "b")
        client._notify_kill_switch("total", "b")
        self.assertEqual(len(got), 2)
        self.assertTrue(client.db.get_setting("mt5_ks_alert_weekly", ""))
        self.assertTrue(client.db.get_setting("mt5_ks_alert_total", ""))

    def test_a_new_period_sends_again(self):
        client = self.make_client()
        got = self.collect(client)
        client.db.set_setting("mt5_ks_alert_weekly", "2020-01-06")  # eski hafta
        client._notify_kill_switch("weekly", "yangi hafta")
        self.assertEqual(len(got), 1)
        self.assertNotEqual(
            client.db.get_setting("mt5_ks_alert_weekly", ""), "2020-01-06"
        )

    def test_without_a_notifier_the_alert_waits_for_telegram(self):
        client = self.make_client()
        client._notify_kill_switch("total", "umumiy DD")
        (text,) = client.drain_alerts()
        self.assertIn("KILL-SWITCH (TOTAL)", text)
        self.assertEqual(client.drain_alerts(), [])

    def test_a_failing_notifier_never_loses_the_alert_or_raises(self):
        client = self.make_client()

        def boom(_text):
            raise RuntimeError("telegram ishlamayapti")

        client.set_kill_switch_notifier(boom)
        client._notify_kill_switch("weekly", "x")
        self.assertEqual(len(client.drain_alerts()), 1)

    def test_notifier_that_declines_keeps_the_alert_queued(self):
        client = self.make_client()
        got = self.collect(client, result=False)
        client._notify_kill_switch("weekly", "x")
        self.assertEqual(len(got), 1)
        self.assertEqual(len(client.drain_alerts()), 1)

    def test_internal_alerts_also_go_through_the_notifier(self):
        client = self.make_client()
        got = self.collect(client)
        client._alert_once("weekly", 1001, "2026-12-07", "tayyor matn")
        client._alert_once("weekly", 1001, "2026-12-07", "tayyor matn")  # bir davr
        self.assertEqual(got, ["tayyor matn"])
        self.assertEqual(client.drain_alerts(), [])

    def test_non_callable_notifier_is_ignored(self):
        client = self.make_client()
        client.set_kill_switch_notifier("matn")
        client._notify_kill_switch("weekly", "x")
        self.assertEqual(len(client.drain_alerts()), 1)

    def test_a_broken_settings_store_does_not_hide_the_alert(self):
        client = self.make_client()
        got = self.collect(client)
        with mock.patch.object(client.db, "get_setting", side_effect=OSError("disk")):
            client._notify_kill_switch("weekly", "x")
        self.assertEqual(len(got), 1)


# ======================================================================================
# 6. Telegram: Haftalik Limit / Umumiy DD / Instrument limiti, Risk Status
# ======================================================================================
class RiskFacade(FakeMt5Facade):
    """Ulangan MT5: kunlik / haftalik / umumiy drawdown holati."""

    def __init__(self, weekly_ok=True, total_ok=True):
        super().__init__()
        self.weekly_ok, self.total_ok = weekly_ok, total_ok

    def get_account_info(self):
        return {
            "connected": True, "login": 123, "server": "S", "balance": 1000.0,
            "equity": 990.0, "free_margin": 900.0, "profit": -10.0,
        }  # fmt: skip

    def check_daily_drawdown(self):
        return True, "OK", {"total_day_pnl": -5.0, "dd_pct": 0.5, "limit_pct": 3.0}

    def check_weekly_drawdown(self):
        stats = {"closed_pnl": -20.0, "floating_pnl": -10.0, "dd_pct": 3.0,
                 "limit_pct": 6.0}  # fmt: skip
        return self.weekly_ok, "x", stats

    def check_total_drawdown(self):
        stats = {"dd_pct": 4.0, "limit_pct": 12.0, "peak_equity": 1030.0,
                 "equity": 990.0}  # fmt: skip
        return self.total_ok, "x", stats


class V276TelegramCase(TelegramCase):
    def make_notifier(self, mt5=None):
        n = super().make_notifier(mt5)
        n.lock = threading.Lock()
        return n

    def menu_texts(self, n):
        return [b["text"] for row in n.sent[0]["kb"]["keyboard"] for b in row]

    def offered(self, n):
        return [
            b["callback_data"]
            for m in n.sent
            if m["kb"] and "inline_keyboard" in m["kb"]
            for row in m["kb"]["inline_keyboard"]
            for b in row
        ]


class TelegramLimitButtonsTests(V276TelegramCase):
    def test_menu_has_weekly_and_total_buttons_with_default_values(self):
        n = self.make_notifier()
        asyncio.run(n._send_mt5_menu(self.ADMIN))
        texts = self.menu_texts(n)
        self.assertIn("📆 Haftalik Limit (6.0%)", texts)
        self.assertIn("🛡 Umumiy DD (12.0%)", texts)
        self.assertIn("📊 Instrument limiti: 1 ta", texts)  # D2 tugmasi buzilmagan

    def test_button_labels_follow_the_saved_values(self):
        n = self.make_notifier()
        n.db.set_setting("mt5_weekly_dd_pct", "10.0")
        n.db.set_setting("mt5_total_dd_pct", "20.0")
        asyncio.run(n._send_mt5_menu(self.ADMIN))
        texts = self.menu_texts(n)
        self.assertIn("📆 Haftalik Limit (10.0%)", texts)
        self.assertIn("🛡 Umumiy DD (20.0%)", texts)

    def test_connected_status_text_lists_both_limits(self):
        n = self.make_notifier(RiskFacade())
        asyncio.run(n._send_mt5_menu(self.ADMIN))
        text = n.sent[0]["text"]
        self.assertIn("Haftalik Limit: <b>-6.0%</b>", text)
        self.assertIn("Umumiy DD: <b>-12.0%</b>", text)

    def test_weekly_button_offers_6_10_15_and_off(self):
        n = self.make_notifier()
        self.type(n, "📆 Haftalik Limit (6.0%)")
        self.assertEqual(
            self.offered(n),
            ["mt5_wk_dd:6", "mt5_wk_dd:10", "mt5_wk_dd:15", "mt5_wk_dd:0"],
        )

    def test_total_button_offers_10_12_20_and_off(self):
        n = self.make_notifier()
        self.type(n, "🛡 Umumiy DD (12.0%)")
        self.assertEqual(
            self.offered(n),
            ["mt5_tot_dd:10", "mt5_tot_dd:12", "mt5_tot_dd:20", "mt5_tot_dd:0"],
        )

    def test_non_admin_gets_no_limit_keyboards(self):
        n = self.make_notifier()
        for text in ("📆 Haftalik Limit (6.0%)", "🛡 Umumiy DD (12.0%)"):
            update = {
                "update_id": 1,
                "message": {"text": text, "from": {"id": 222}, "chat": {"id": 222}},
            }
            state = {"ai_requests": [], "settings": {}}  # oddiy matn AI chatga ketadi
            asyncio.run(
                n.handle_update(
                    update, state, {"symbols": ["EUR/USD"]}, FakeSession(),
                    self.path("off.txt"),
                )
            )  # fmt: skip
        self.assertEqual(self.offered(n), [])

    def test_choosing_values_saves_them_to_sqlite(self):
        n = self.make_notifier()
        for data, key, want in (
            ("mt5_wk_dd:10", "mt5_weekly_dd_pct", "10.0"),
            ("mt5_wk_dd:0", "mt5_weekly_dd_pct", "0.0"),
            ("mt5_tot_dd:20", "mt5_total_dd_pct", "20.0"),
            ("mt5_tot_dd:0", "mt5_total_dd_pct", "0.0"),
            ("mt5_max_pos:3", "mt5_max_pos_per_symbol", "3"),
            ("mt5_max_pos:0", "mt5_max_pos_per_symbol", "0"),
        ):
            self.press(n, data)
            self.assertEqual(n.db.get_setting(key, "?"), want, data)
        self.assertEqual(
            DatabaseManager_get(self.path("tg.db"), "mt5_total_dd_pct"), "0.0"
        )

    def test_confirmation_message_and_refreshed_menu_follow_a_choice(self):
        n = self.make_notifier()
        self.press(n, "mt5_wk_dd:15")
        self.assertIn("-15%", n.sent[0]["text"])
        self.press(n, "mt5_wk_dd:0")
        self.assertTrue(any("O'chirildi (0%)" in m["text"] for m in n.sent))
        keyboards = [
            [b["text"] for row in m["kb"]["keyboard"] for b in row]
            for m in n.sent
            if m["kb"] and "keyboard" in m["kb"]
        ]
        self.assertIn("📆 Haftalik Limit (15.0%)", keyboards[0])
        self.assertIn("📆 Haftalik Limit (0.0%)", keyboards[-1])

    def test_forged_callback_values_are_rejected_and_change_nothing(self):
        n = self.make_notifier()
        for prefix, key in (
            ("mt5_wk_dd", "mt5_weekly_dd_pct"),
            ("mt5_tot_dd", "mt5_total_dd_pct"),
        ):
            for bad in ("101", "-1", "abc", "nan", "inf", "1;DROP TABLE x", ""):
                self.press(n, f"{prefix}:{bad}")
            self.assertEqual(n.db.get_setting(key, "yo'q"), "yo'q", prefix)
        for bad in ("21", "-1", "1.5", "abc", "nan", ""):
            self.press(n, f"mt5_max_pos:{bad}")
        self.assertEqual(n.db.get_setting("mt5_max_pos_per_symbol", "yo'q"), "yo'q")
        self.assertTrue(any("❌" in m["text"] for m in n.sent))

    def test_non_admin_cannot_press_the_new_callbacks(self):
        n = self.make_notifier()
        for data in ("mt5_wk_dd:10", "mt5_tot_dd:10", "mt5_max_pos:3"):
            self.press(n, data, who="222")
        for key in ("mt5_weekly_dd_pct", "mt5_total_dd_pct", "mt5_max_pos_per_symbol"):
            self.assertEqual(n.db.get_setting(key, "yo'q"), "yo'q", key)

    def test_the_v276_instrument_button_text_also_opens_the_limit_menu(self):
        n = self.make_notifier()
        self.type(n, "📊 Instrument limiti (1 ta)")  # v27.6 yozuvi
        self.assertIn("mt5_poslim:1", self.offered(n))


def DatabaseManager_get(path, key):
    from utils.database import DatabaseManager

    return DatabaseManager(path).get_setting(key)


class TelegramRiskStatusTests(V276TelegramCase):
    def status(self, mt5):
        n = self.make_notifier(mt5)
        self.type(n, "⚖️ Risk Status")
        return n.sent[-1]["text"]

    def test_status_shows_daily_weekly_and_total_lines(self):
        text = self.status(RiskFacade())
        self.assertIn("Bugungi P&L", text)
        self.assertIn("Haftalik P&L: <b>$-30.00</b>", text)
        self.assertIn("-6.0%", text)
        self.assertIn("Umumiy DD: <b>-4.0%</b>", text)
        self.assertIn("-12.0%", text)
        self.assertIn("Holat barqaror", text)

    def test_status_warns_when_a_kill_switch_is_active(self):
        for facade in (RiskFacade(weekly_ok=False), RiskFacade(total_ok=False)):
            text = self.status(facade)
            self.assertIn("DIQQAT", text)
            self.assertNotIn("Holat barqaror", text)

    def test_status_without_a_connected_account_has_no_dd_lines(self):
        text = self.status(FakeMt5Facade())
        self.assertNotIn("Haftalik P&L", text)
        self.assertNotIn("Umumiy DD", text)
        self.assertIn("JORIY RISK HOLATI", text)


class TelegramKillSwitchNotifierTests(V276TelegramCase):
    def test_sync_alert_schedules_a_send_inside_a_running_loop(self):
        n = self.make_notifier()

        async def scenario():
            ok = n._sync_kill_switch_alert("🚨 test")
            await asyncio.sleep(0)
            return ok

        self.assertTrue(asyncio.run(scenario()))
        self.assertEqual([m["text"] for m in n.sent], ["🚨 test"])

    def test_sync_alert_without_a_loop_declines_instead_of_losing_the_text(self):
        n = self.make_notifier()
        self.assertFalse(n._sync_kill_switch_alert("x"))
        self.assertEqual(n.sent, [])

    def test_notifier_is_wired_in_the_constructor(self):
        from utils import telegram as tg
        from utils.database import DatabaseManager

        db = DatabaseManager(self.path("ctor.db"))
        with mock.patch.object(tg, "AIEngine"), mock.patch.object(
            tg, "DatabaseManager", return_value=db
        ), mock.patch.object(tg, "RobotManager"):
            n = tg.TelegramNotifier(
                {"telegram": {"bot_token": "T", "chat_id": ["1"]}}, threading.Lock()
            )
        self.assertEqual(n.mt5._ks_notifier, n._sync_kill_switch_alert)


# ======================================================================================
# 7. Dashboard: /api/chart/<sym_key>
# ======================================================================================
class ChartRouteTests(TempDirCase):
    def make_client(self, logged=True):
        patcher = mock.patch.dict(os.environ, {"DASHBOARD_PASSWORD": "Test-Parol-123!"})
        patcher.start()
        self.addCleanup(patcher.stop)
        charts = os.path.join(self.tmp, "charts")
        os.makedirs(charts)
        patcher = mock.patch.object(chart_store, "charts_dir", return_value=charts)
        patcher.start()
        self.addCleanup(patcher.stop)
        state = {
            "symbols": {
                "XAU/USD": {
                    "price": 2650.5,
                    "chart_url": "/api/chart/XAU_USD?t=1",
                    "ai_reason": "Bullish FVG",
                    "ai_verdict": "APPROVE",
                }
            },
            "ai_requests": [], "terminal": {}, "signals_log": [],
        }  # fmt: skip
        app = dashboard.create_app(state, {"symbols": ["XAU/USD"]}, threading.Lock())
        client = app.test_client()
        if logged:
            client.post("/login", data={"password": "Test-Parol-123!"})
        self.charts, self.state = charts, state
        return client

    def put(self, name, data=PNG_BYTES):
        with open(os.path.join(self.charts, name), "wb") as fh:
            fh.write(data)

    def test_login_is_required(self):
        client = self.make_client(logged=False)
        self.put("XAU_USD.png")
        resp = client.get("/api/chart/XAU_USD")
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.get_json(), {"err": "unauth"})

    def test_serves_the_saved_png_with_private_cache(self):
        client = self.make_client()
        self.put("XAU_USD.png")
        resp = client.get("/api/chart/XAU_USD?t=123")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.mimetype, "image/png")
        self.assertEqual(resp.data, PNG_BYTES)
        self.assertIn("private", resp.headers.get("Cache-Control", ""))

    def test_missing_chart_is_404(self):
        client = self.make_client()
        self.assertEqual(client.get("/api/chart/EUR_USD").status_code, 404)

    def test_bad_keys_are_400(self):
        client = self.make_client()
        self.put("a.b.png")
        for bad in ("a.b", "x" * 41, "CON", "nul", "a b", "a%00b"):
            self.assertEqual(client.get(f"/api/chart/{bad}").status_code, 400, bad)

    def test_path_traversal_cannot_leave_the_charts_folder(self):
        client = self.make_client()
        with open(os.path.join(self.tmp, "secret.png"), "wb") as fh:
            fh.write(b"SECRET")
        for bad in ("..%2Fsecret", "%2e%2e%2fsecret", "....//secret"):
            resp = client.get(f"/api/chart/{bad}")
            self.assertIn(resp.status_code, (400, 404), bad)
            self.assertNotIn(b"SECRET", resp.data, bad)

    def test_v276_chart_urls_pass_through_symbols_data(self):
        client = self.make_client()
        data = client.get("/api/symbols_data").get_json()["symbols"]["XAU/USD"]
        self.assertEqual(data["chart_url"], "/api/chart/XAU_USD?t=1")
        self.assertEqual(data["ai_reason"], "Bullish FVG")
        self.assertEqual(data["ai_verdict"], "APPROVE")

    def test_ai_verdict_is_whitelisted(self):
        client = self.make_client()
        for raw, want in (("REJECT", "REJECT"), ("NO_AI", "NO_AI"), ("<b>x</b>", ""),
                          (None, ""), (5, "")):  # fmt: skip
            self.state["symbols"]["XAU/USD"]["ai_verdict"] = raw
            got = client.get("/api/symbols_data").get_json()["symbols"]["XAU/USD"]
            self.assertEqual(got["ai_verdict"], want, raw)

    def test_is_chart_url_accepts_both_routes_and_nothing_else(self):
        ok = (
            "/static/charts/EUR_USD.png?v=1",
            "/static/charts/EUR_USD.png",
            "/api/chart/XAU_USD?t=1700000000",
            "/api/chart/XAU_USD",
            "/api/chart/XAU_USD?v=5",
        )
        bad = (
            "/api/chart/../x?t=1", "/api/chart/x?t=abc", "/api/chart/",
            "/api/chart/a.b",
            "http://evil/api/chart/x", "//evil/api/chart/x", "javascript:alert(1)",
            "/api/chart/" + "x" * 41, None, 5,
        )  # fmt: skip
        for url in ok:
            self.assertTrue(chart_store.is_chart_url(url), url)
        for url in bad:
            self.assertFalse(chart_store.is_chart_url(url), url)


# ======================================================================================
# 8. bot.py: _sanitize_sym, _update_symbol_dashboard, AI natijasi kartaga
# ======================================================================================
@unittest.skipIf(BotCase is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class BotDashboardCompatTests(BotCase):
    def setUp(self):
        super().setUp()
        self.charts = os.path.join(self.tmp, "charts")
        os.makedirs(self.charts)
        patcher = mock.patch.object(chart_store, "charts_dir", return_value=self.charts)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sanitize_sym_matches_v276_on_normal_symbols(self):
        from bot import GeminiBot

        cases = {
            "EUR/USD": "EUR_USD", "XAU/USD": "XAU_USD", "BTC/USDT": "BTC_USDT",
            "S&P500": "S_P500", None: "UNKNOWN", "": "UNKNOWN", "../../x": "x",
        }  # fmt: skip
        for raw, want in cases.items():
            self.assertEqual(GeminiBot._sanitize_sym(raw), want, raw)

    def test_update_symbol_dashboard_writes_chart_and_card(self):
        bot = self.make_bot()
        bot._update_symbol_dashboard(
            "EUR/USD", BotSig(), chart_bytes=PNG_BYTES,
            ai_reason="Bullish FVG + OTE", ai_verdict="APPROVE",
        )  # fmt: skip
        card = bot.bot_state["symbols"]["EUR/USD"]
        self.assertTrue(chart_store.is_chart_url(card["chart_url"]))
        self.assertTrue(os.path.exists(os.path.join(self.charts, "EUR_USD.png")))
        self.assertEqual(card["ai_reason"], "Bullish FVG + OTE")
        self.assertEqual(card["ai_verdict"], "APPROVE")
        self.assertEqual(card["smc_summary"]["direction"], "BUY")
        self.assertTrue(card["last_analysis_time"])
        self.assertEqual(card["price"], 1.1)  # eski maydonlar saqlanadi

    def test_update_symbol_dashboard_defaults_and_empty_reason_keeps_old_text(self):
        bot = self.make_bot()
        bot.bot_state["symbols"]["EUR/USD"]["ai_reason"] = "oldingi sabab"
        bot._update_symbol_dashboard("EUR/USD", BotSig())
        card = bot.bot_state["symbols"]["EUR/USD"]
        self.assertEqual(card["ai_reason"], "oldingi sabab")
        self.assertEqual(card["ai_verdict"], "PENDING")
        self.assertNotIn("chart_url", card)

    def test_update_symbol_dashboard_ignores_an_invalid_png(self):
        bot = self.make_bot()
        bot._update_symbol_dashboard("EUR/USD", BotSig(), chart_bytes=b"png emas")
        self.assertNotIn("chart_url", bot.bot_state["symbols"]["EUR/USD"])
        self.assertEqual(os.listdir(self.charts), [])

    def test_update_symbol_dashboard_never_raises(self):
        bot = self.make_bot()
        bot._update_symbol_dashboard("EUR/USD", NS(), chart_bytes=PNG_BYTES)
        bot._update_symbol_dashboard(None, None)
        with mock.patch("bot.save_state", side_effect=OSError("disk")):
            bot._update_symbol_dashboard("EUR/USD", BotSig())

    def test_publish_analysis_still_works_after_the_refactor(self):
        bot = self.make_bot()
        asyncio.run(
            bot._publish_analysis(
                "EUR/USD", BotSig(), bot_df(), PNG_BYTES, "APPROVE", "sabab"
            )
        )
        card = bot.bot_state["symbols"]["EUR/USD"]
        self.assertTrue(chart_store.is_chart_url(card["chart_url"]))
        self.assertEqual(card["ai_reason"], "sabab")


@unittest.skipIf(BotCase is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class BotAiRequestFeedsTheCardTests(BotCase):
    """Dashboarddagi «Analiz so'rash»: natija va grafik simvol kartasiga ham tushadi."""

    def setUp(self):
        super().setUp()
        self.charts = os.path.join(self.tmp, "charts")
        os.makedirs(self.charts)
        patcher = mock.patch.object(chart_store, "charts_dir", return_value=self.charts)
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, text="SMC tahlil: <b>BUY</b> zonasi"):
        from unittest.mock import AsyncMock

        bot = self.make_bot()
        bot.exchange = mock.Mock(fetch_ohlcv=AsyncMock(return_value=None))
        bot.telegram.send_action = AsyncMock()
        bot.telegram.get_ai_analysis = AsyncMock(return_value=text)
        bot.telegram.admins = ["555"]
        return bot

    async def test_technical_request_updates_reason_chart_and_time(self):
        bot = self.make()
        await bot._handle_ai(
            {"type": "technical", "symbol": "EUR/USD", "image": io.BytesIO(PNG_BYTES)}
        )
        card = bot.bot_state["symbols"]["EUR/USD"]
        self.assertIn("SMC tahlil", card["ai_reason"])
        self.assertIn("<b>BUY</b>", card["ai_reason"])  # xom matn (faqat textContent)
        self.assertTrue(chart_store.is_chart_url(card["chart_url"]))
        self.assertTrue(card["last_analysis_time"])
        self.assertEqual(card["price"], 1.1)

    async def test_request_without_an_image_still_updates_the_reason(self):
        bot = self.make()
        await bot._handle_ai({"type": "technical", "symbol": "EUR/USD"})
        card = bot.bot_state["symbols"]["EUR/USD"]
        self.assertIn("SMC tahlil", card["ai_reason"])
        self.assertNotIn("chart_url", card)

    async def test_raw_bytes_image_is_accepted_too(self):
        bot = self.make()
        await bot._handle_ai(
            {"type": "scalping", "symbol": "EUR/USD", "image": PNG_BYTES}
        )
        self.assertTrue(
            chart_store.is_chart_url(bot.bot_state["symbols"]["EUR/USD"]["chart_url"])
        )

    async def test_chat_and_mentor_answers_do_not_overwrite_the_card(self):
        bot = self.make()
        bot.bot_state["symbols"]["EUR/USD"]["ai_reason"] = "signal sababi"
        for kind in ("chat", "mentor_qa", "mentor_lessons"):
            await bot._handle_ai({"type": kind, "symbol": "EUR/USD", "text": "salom"})
        self.assertEqual(
            bot.bot_state["symbols"]["EUR/USD"]["ai_reason"], "signal sababi"
        )

    async def test_special_and_unknown_symbols_never_create_cards(self):
        bot = self.make()
        before = set(bot.bot_state["symbols"])
        for sym in ("SMC", "ALL", "XRP/USD"):
            await bot._handle_ai({"type": "technical", "symbol": sym})
        self.assertEqual(set(bot.bot_state["symbols"]), before)

    async def test_an_error_text_is_not_stored_as_the_reason(self):
        bot = self.make(text="❌ XATO: kalit yaroqsiz")
        await bot._handle_ai({"type": "technical", "symbol": "EUR/USD"})
        self.assertNotIn("ai_reason", bot.bot_state["symbols"]["EUR/USD"])

    async def test_state_write_failure_does_not_stop_the_telegram_reply(self):
        bot = self.make()
        with mock.patch("bot.save_state", side_effect=OSError("disk")):
            await bot._handle_ai({"type": "technical", "symbol": "EUR/USD"})
        bot.telegram.send.assert_awaited()

    async def test_missing_fields_use_the_v276_defaults(self):
        bot = self.make()
        bot.bot_state["symbols"]["XAU/USD"] = {"price": 2000.0}
        await bot._handle_ai({"chat_id": "777"})
        self.assertEqual(bot.telegram.send.await_args.kwargs["cid"], "777")
        self.assertIn("XAU/USD", bot.bot_state["last_ai_report"])


# ======================================================================================
# 9. core/indicator.py: mplfinance ixtiyoriy
# ======================================================================================
class IndicatorWithoutMplfinanceTests(unittest.TestCase):
    def frame(self):
        idx = pd.date_range("2026-12-10", periods=60, freq="15min")
        base = pd.Series(range(60), index=idx, dtype=float) + 100.0
        return pd.DataFrame(
            {"open": base, "high": base + 1, "low": base - 1, "close": base + 0.5,
             "volume": 1.0}, index=idx)  # fmt: skip

    def test_chart_is_empty_bytes_when_the_library_is_missing(self):
        ind = indicator_module.GeminiIndicator({})
        out = io.StringIO()
        with mock.patch.object(indicator_module, "mpf", None):
            with contextlib.redirect_stdout(out):
                data = ind.draw_chart_bytes(self.frame(), "EUR/USD")
        self.assertEqual(data, b"")
        # Oldindan tekshiruv: istisno ushlanib "xato" sifatida chop etilmaydi
        self.assertNotIn("draw_chart_bytes error", out.getvalue())

    def test_import_has_a_guard(self):
        with open(indicator_module.__file__, encoding="utf-8") as fh:
            source = fh.read()
        self.assertIn("except ImportError", source)
        self.assertRegex(source, r"mpf\s*=\s*None")


if __name__ == "__main__":
    unittest.main()
