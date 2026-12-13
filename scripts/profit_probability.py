"""Foyda ko'rish ehtimoli: soya jurnali natijalaridan yoki stsenariy formulasidan.

    python scripts/profit_probability.py                       # APPROVE bo'yicha
    python scripts/profit_probability.py --verdict ALL --trades 200 --risk-pct 1
    python scripts/profit_probability.py --scenario --rr 1.5   # formula jadvali

Haqiqiy natijalar soya jurnalidan (``data/shadow_journal.db``) olinadi: AI
tasdiqlagan signallar (APPROVE), rad etilganlar (REJECT) yoki hammasi (ALL).
``--cost-r`` har savdodan ayiriladigan xarajat (spred + komissiya + slippage, R
birligida). 30 tadan kam yopilgan signalda natija "yetarli emas" deb belgilanadi.
Bu prognoz yoki kafolat emas.
Loyiha papkasidan ishga tushiring.
"""

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils import profit_probability as pp  # noqa: E402
from utils import shadow_journal as sj  # noqa: E402

VERDICT_CHOICES = ("APPROVE", "REJECT", "ALL")


def _number(low: float, high: float, name: str, integer: bool = False):
    def parse(text: str):
        try:
            value = int(text) if integer else float(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{name}: son kerak: {text!r}")
        if not low <= value <= high or value != value:
            raise argparse.ArgumentTypeError(f"{name}: {low:g} .. {high:g} oralig'ida")
        return value

    return parse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Foyda ehtimoli hisoblagich")
    parser.add_argument(
        "--db", default=sj.DEFAULT_DB_PATH, help="shadow_journal.db yo'li"
    )
    parser.add_argument(
        "--verdict", choices=VERDICT_CHOICES, default="APPROVE", help="signallar guruhi"
    )
    parser.add_argument(
        "--days",
        type=_number(1, 3650, "days", True),
        default=None,
        help="faqat oxirgi N kun (standart: hammasi)",
    )
    parser.add_argument(
        "--trades",
        type=_number(1, 5000, "trades", True),
        default=100,
        help="kelajakdagi savdolar soni (100)",
    )
    parser.add_argument(
        "--risk-pct",
        type=_number(0.01, 100, "risk-pct"),
        default=1.0,
        help="har savdoda kapitalning necha % i xavf ostida (1.0)",
    )
    parser.add_argument(
        "--dd-limit",
        type=_number(0, 100, "dd-limit"),
        default=12.0,
        help="umumiy drawdown limiti, % (12)",
    )
    parser.add_argument(
        "--cost-r",
        type=_number(0, 5, "cost-r"),
        default=0.05,
        help="har savdo xarajati, R birligida (0.05)",
    )
    parser.add_argument(
        "--trials",
        type=_number(100, 200000, "trials", True),
        default=5000,
        help="Monte-Karlo yo'llari soni (5000)",
    )
    parser.add_argument(
        "--iterations",
        type=_number(100, 200000, "iterations", True),
        default=5000,
        help="bootstrap takrorlari (5000)",
    )
    parser.add_argument(
        "--seed", type=int, default=None, help="tasodifiy urug' (takrorlash uchun)"
    )
    parser.add_argument(
        "--scenario", action="store_true", help="jurnal o'rniga formula jadvali"
    )
    parser.add_argument(
        "--rr",
        type=_number(0.1, 20, "rr"),
        default=1.5,
        help="stsenariy uchun TP/SL nisbati (1.5)",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)

    if args.scenario:
        table = pp.scenario_table(rr=args.rr, cost_r=args.cost_r)
        print(pp.format_scenario_text(table, args.rr))
        return 0

    if not os.path.exists(args.db):
        print(f"Soya jurnali topilmadi: {args.db}. Avval bot ishlab, signal yozilsin.")
        return 2
    journal = sj.ShadowJournal(args.db)
    since = None
    if args.days:
        since = datetime.now(timezone.utc) - timedelta(days=args.days)
    verdict = None if args.verdict == "ALL" else args.verdict
    values = journal.closed_r_values(verdict, since)
    report = pp.assess(
        values,
        n_future=args.trades,
        risk_pct=args.risk_pct,
        seed=args.seed,
        iterations=args.iterations,
        trials=args.trials,
        dd_limit_pct=args.dd_limit,
        cost_r=args.cost_r,
    )
    print(pp.format_text(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
