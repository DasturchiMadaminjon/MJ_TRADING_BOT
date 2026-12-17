"""Mijoz ilovasi (mj_trading_client.py) uchun bot ishga tushirgichini (bat) topish.

Tkinter ga bog'liq emas — testlanadi. Fayl nomlari: `bot.bat` (hujjatlardagi nom),
`bot_bat.bat` (repodagi nom, mazmuni bir xil) va `bot_start.bat` (24/7 orqa fon).
Qidiruv ilova papkasidan boshlanadi (joriy papka emas) va 2 daraja yuqoriga ko'tariladi:
EXE `dist\\MJ_TRADING\\` ichidan ishga tushsa ham loyiha papkasidagi fayl topiladi.
"""

import os
from typing import Iterable, List, Optional

LAUNCHER_NAMES = ("bot.bat", "bot_bat.bat", "bot_start.bat")
PARENT_LEVELS = 2


def search_dirs(app_dir: str, cwd: Optional[str] = None) -> List[str]:
    """Qidiriladigan papkalar tartibi: ilova papkasi, joriy papka, ularning 2 daraja ota-papkalari."""
    out: List[str] = []

    def add(d: str) -> None:
        d = os.path.abspath(d)
        if d not in out:
            out.append(d)

    roots = [app_dir] + ([cwd] if cwd else [])
    for root in roots:
        add(root)
    for root in roots:
        cur = os.path.abspath(root)
        for _ in range(PARENT_LEVELS):
            cur = os.path.dirname(cur)
            add(cur)
    return out


def find_launcher(dirs: Iterable[str], names: Iterable[str] = LAUNCHER_NAMES) -> Optional[str]:
    """Birinchi mavjud ishga tushirgich yo'li (papka tartibi ustun, keyin nom tartibi)."""
    names = tuple(names)
    for d in dirs:
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p):
                return p
    return None


def not_found_message(dirs: Iterable[str], names: Iterable[str] = LAUNCHER_NAMES) -> str:
    """Topilmaganda foydalanuvchiga nima qidirilgani va qayerdan aytiladigan matn."""
    shown = "\n".join(f"  • {d}" for d in dirs)
    return (
        f"Botni ishga tushiruvchi fayl topilmadi ({', '.join(names)}).\n"
        f"Qidirilgan papkalar:\n{shown}\n"
        f"Faylni shu papkalardan biriga qo'ying (yoki ilovani loyiha papkasidan ishga tushiring)."
    )
