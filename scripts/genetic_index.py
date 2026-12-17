"""GENETIK_KOD.md dagi AUTO bloklarni koddan yangilaydi yoki tekshiradi.

    python scripts/genetic_index.py            # eskirgan bloklar nomini chop etadi (0 = hammasi joyida, 1 = eskirgan)
    python scripts/genetic_index.py --check    # xuddi shu (CI uchun)
    python scripts/genetic_index.py --write    # AUTO bloklarni qayta yozadi

Loyiha papkasidan ishga tushiring. Faqat `<!-- AUTO:... -->` orasidagi matnga tegadi;
qo'lda yozilgan bo'limlar o'zgarmaydi. Tarmoq va maxfiy qiymatlar ishlatilmaydi.
"""

import os
import sys
from pathlib import Path

ROOT = Path(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, str(ROOT))

from utils import genetic_code  # noqa: E402

DOC_NAME = "GENETIK_KOD.md"


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    write = "--write" in args
    doc_path = ROOT / DOC_NAME
    if not doc_path.is_file():
        print(f"XATO: {DOC_NAME} topilmadi ({doc_path})")
        return 1
    text = doc_path.read_text(encoding="utf-8")
    blocks = genetic_code.render_all(ROOT)
    stale = genetic_code.stale_blocks(text, blocks)
    if write:
        new_text = genetic_code.apply_blocks(text, blocks)
        if new_text != text:
            doc_path.write_text(new_text, encoding="utf-8", newline="\n")
        print(f"{DOC_NAME}: yangilandi ({', '.join(stale) if stale else 'o`zgarish yo`q'})")
        return 0
    if stale:
        print(f"{DOC_NAME} eskirgan bloklar: {', '.join(stale)}")
        print("Yangilash: python scripts/genetic_index.py --write")
        return 1
    print(f"{DOC_NAME}: hammasi koddan chiqarilgan matn bilan mos.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
