"""MT5 risk sozlamalarini ko'rish/o'zgartirish.

    python scripts/risk_guard_settings.py                 # hozirgi qiymatlar
    python scripts/risk_guard_settings.py open_risk 8     # umumiy ochiq risk 8%
    python scripts/risk_guard_settings.py open_risk 0     # shu tekshiruvni o'chirish
    python scripts/risk_guard_settings.py precheck 0      # kunlik byudjet: o'chiq
    python scripts/risk_guard_settings.py weekly_dd 6     # haftalik zarar limiti, %
    python scripts/risk_guard_settings.py total_dd 12     # umumiy drawdown kill-switch, %
    python scripts/risk_guard_settings.py max_pos_per_symbol 2   # instrument limiti (0 = cheklovsiz)
    python scripts/risk_guard_settings.py max_pos 2              # xuddi shu (v27.6 qisqa nomi)
    python scripts/risk_guard_settings.py kill_reset      # kill-switch ni o'chirish, pik qayta boshlanadi

Bot ishlab turganda ham ishlaydi: o'zgarish keyingi savdo urinishidan kuchga kiradi.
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

from utils.database import DatabaseManager  # noqa: E402
from utils.risk_settings import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:], DatabaseManager()))
