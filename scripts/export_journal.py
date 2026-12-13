"""Savdo jurnalini CSV ga chiqarish (kitob: barcha savdolarni jurnalga yozing).

    python scripts/export_journal.py                      # so'nggi 30 kun -> logs/journal_YYYYMMDD.csv
    python scripts/export_journal.py --days 90 --out jurnal.csv

CSV ni Excel/Google Sheets da oching va har zarar uchun "Izoh" ustuniga sababini yozing.
Loyiha papkasidan ishga tushiring (DB yo'li DB_PATH yoki logs/bot_data.db).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:  # .env dagi DB_PATH ni o'qish (bot ham shunday qiladi)
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

import yaml  # noqa: E402

from utils.database import DatabaseManager  # noqa: E402
from utils.journal import main  # noqa: E402


def _config() -> dict:
    try:
        with open("config/settings.yaml", "r", encoding="utf-8") as fh:
            return yaml.safe_load(fh) or {}
    except (OSError, yaml.YAMLError):
        return {}


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:], DatabaseManager(), _config()))
