"""Soya jurnali bo'yicha haftalik hisobot (APPROVE / REJECT / BARCHA) -> CSV.

    python scripts/weekly_report.py                       # so'nggi 7 kun -> data/weekly_report.csv
    python scripts/weekly_report.py --days 30 --out hisobot.csv
    python scripts/weekly_report.py --db data/shadow_journal.db --no-print
    python scripts/weekly_report.py --journal data/shadow_journal.jsonl --csv hisobot.csv

Ustunlar: savdo soni, Win Rate %, o'rtacha R, Expectancy (E = p*W - (1-p)*L), Profit Factor,
Max Drawdown (R), ketma-ket zararlar. Signal vaqti oraliqqa tushganlar sanaladi; hali
hal bo'lmagan (OPEN) va muddati o'tgan (EXPIRED) signallar statistikaga kirmaydi.
``--journal`` (v27.6 JSONL jurnali) berilsa hisobot R-birlikda, ALL/APPROVE/REJECT guruhlari
bo'yicha chiqadi (``--days`` filtri ishlamaydi, hamma yozuv sanaladi); ``--csv`` - ``--out``
ning sinonimi. Fayl yo'q bo'lsa hisobot bo'sh (chiqish kodi 0).
Loyiha papkasidan ishga tushiring.
"""

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import shadow_jsonl as sjl  # noqa: E402
from utils import shadow_journal as sj  # noqa: E402

DEFAULT_OUT = os.path.join("data", "weekly_report.csv")


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"butun son kerak: {text!r}")
    if not 1 <= value <= 3650:
        raise argparse.ArgumentTypeError("kunlar 1 dan 3650 gacha bo'lishi kerak")
    return value


def _utc_time(text: str) -> datetime:
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"ISO vaqt kerak (2026-12-12T00:00:00): {text!r}"
        )
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Soya jurnali haftalik hisoboti")
    parser.add_argument(
        "--db", default=sj.DEFAULT_DB_PATH, help="shadow_journal.db yo'li"
    )
    parser.add_argument(
        "--days", type=_positive_int, default=7, help="oxirgi N kun (7)"
    )
    parser.add_argument(
        "--out", "--csv", dest="out", default=DEFAULT_OUT, help="CSV chiqish yo'li"
    )
    parser.add_argument(
        "--journal",
        default=None,
        help="v27.6 JSONL jurnali yo'li (berilsa SQLite o'rniga shu o'qiladi)",
    )
    parser.add_argument(
        "--now", type=_utc_time, default=None, help="hisob nuqtasi (test uchun)"
    )
    parser.add_argument(
        "--no-print", action="store_true", help="jadvalni konsolga chiqarma"
    )
    return parser


def _jsonl_report(args: argparse.Namespace) -> int:
    """v27.6 JSONL jurnalidan R-birlikdagi hisobot (konsol + CSV)."""
    entries = sjl.load_entries(args.journal)
    summary = sjl.summarize_journal(entries)
    out_csv = sjl.export_weekly_csv(entries, args.out)
    if not args.no_print:
        print("=== HAFTALIK SOYA REJIMI HISOBOTI (R-BIRLIKDA) ===")
        for grp in ("ALL", "APPROVE", "REJECT"):
            st = summary[grp]
            print(
                f"[{grp:<7}] Signallar: {st['total_signals']} | "
                f"Yopiq: {st['closed_count']} | WinRate: {st['win_rate_pct']}% | "
                f"AvgR: {st['avg_r']} | Expectancy: {st['expectancy_r']}R | "
                f"PF: {st['profit_factor']} | MaxDD: {st['max_drawdown_r']}R | "
                f"Streak: {st['max_loss_streak']}"
            )
        print(f"CSV eksport qilindi: {out_csv}")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.journal:
        return _jsonl_report(args)
    until = (args.now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    since = until - timedelta(days=args.days)
    report = sj.ShadowJournal(args.db).report(since=since, until=until)
    sj.write_report_csv(report, args.out)
    if not args.no_print:
        print(sj.format_report_text(report))
        print(f"\nCSV: {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
