"""Bilim bazasi qamrovini tekshirish (kitob talablari kalit so'zlari bormi).

python scripts/kb_tekshiruv.py                 # ./bilim_bazasi
python scripts/kb_tekshiruv.py D:/titan/bilim_bazasi
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.kb_check import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
