"""requirements.txt ni o'rnatilgan kutubxonalar versiyalari bilan to'ldirish.

    python scripts/update_requirements.py              # reja (hech narsa yozilmaydi)
    python scripts/update_requirements.py --write      # requirements.txt ni yangilash
    python scripts/update_requirements.py --add mplfinance --write  # qo'lda qo'shish
    python scripts/update_requirements.py --exclude ccxt --write    # ccxt ga tegmaslik

Avval paketni o'rnating (masalan: pip install mplfinance), keyin shu skriptni ishga
tushiring: u loyiha importlarini topib, o'rnatilgan versiyalarni `paket==versiya`
ko'rinishida yozadi. Qator o'chirmaydi, eski nusxani requirements.txt.bak ga saqlaydi.
.env va boshqa maxfiy fayllarni o'qimaydi.
Botni ishga tushiradigan virtual muhitdan (.venv) yurgizing: versiyalar shundan olinadi.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from utils.requirements_sync import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
