"""Haftalik Soya rejimi (Shadow Mode) hisoboti va CSV eksport skripti."""

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from utils.shadow_journal import (  # noqa: E402
    DEFAULT_JOURNAL_PATH,
    export_weekly_csv,
    load_entries,
    summarize_journal,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Soya rejimi haftalik R-hisoboti")
    parser.add_argument("--journal", default=DEFAULT_JOURNAL_PATH, help="JSONL jurnal yo'li")
    parser.add_argument("--csv", default="data/weekly_report.csv", help="CSV chiqish yo'li")
    args = parser.parse_args()

    entries = load_entries(args.journal)
    summary = summarize_journal(entries)
    out_csv = export_weekly_csv(entries, args.csv)

    print("=== HAFTALIK SOYA REJIMI HISOBOTI (R-BIRLIKDA) ===")
    for grp in ("ALL", "APPROVE", "REJECT"):
        s = summary[grp]
        print(
            f"[{grp:<7}] Signallar: {s['total_signals']} | Yopiq: {s['closed_count']} | "
            f"WinRate: {s['win_rate_pct']}% | AvgR: {s['avg_r']} | "
            f"Expectancy: {s['expectancy_r']}R | PF: {s['profit_factor']} | "
            f"MaxDD: {s['max_drawdown_r']}R | Streak: {s['max_loss_streak']}"
        )
    print(f"CSV eksport qilindi: {out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
