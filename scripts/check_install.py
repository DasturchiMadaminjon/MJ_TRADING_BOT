"""O'rnatishni tekshirish: "bot ishlamadi" bo'lsa shu skriptni ishga tushiring.

    python scripts/check_install.py                 # hammasi
    python scripts/check_install.py --skip-imports  # import sinovisiz (tez)

Loyiha papkasidan ishga tushiring. Chiqish kodi: 0 = XATO yo'q, 1 = XATO bor.
Hech narsani o'zgartirmaydi va .env qiymatlarini chop etmaydi.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.install_check import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
