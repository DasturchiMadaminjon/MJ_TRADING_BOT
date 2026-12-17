"""Bir xil setup AI ga va Telegramga qayta-qayta yuborilmasin.

Skaner har ~3 daqiqada ishlaydi, yopilmagan sham esa soat davomida bir xil BOS
shartini beradi. Eski dedup kaliti `entry` ni o'z ichiga olgani uchun (u har tsiklda
o'zgaradi) takror ushlanmasdi. Bu darvoza (simvol, yo'nalish) bo'yicha ishlaydi.
"""

import re
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Tuple

_MINUTES = {"m": 1, "h": 60, "d": 1440}


class SignalGate:
    def __init__(self, window_min: float = 60):
        self.window = timedelta(minutes=window_min)
        self._seen: Dict[Tuple[str, str], datetime] = {}

    @staticmethod
    def window_for_timeframe(timeframe: str) -> int:
        """Taymfreym uzunligi, lekin 30 daqiqadan kam emas (noma'lum bo'lsa 60)."""
        match = re.fullmatch(r"(\d+)([mhd])", str(timeframe or "").strip().lower())
        if not match:
            return 60
        return max(30, int(match.group(1)) * _MINUTES[match.group(2)])

    @staticmethod
    def _key(symbol: str, direction: str) -> Tuple[str, str]:
        return str(symbol).upper(), str(direction).lower()

    def _prune(self, now: datetime) -> None:
        cutoff = now - self.window
        self._seen = {k: t for k, t in self._seen.items() if t > cutoff}

    def allow(
        self, symbol: str, direction: str, now: Optional[datetime] = None
    ) -> bool:
        """True: setup yangi, qayta ishlansin (va darvoza yopiladi)."""
        now = now or datetime.now(timezone.utc)
        self._prune(now)
        key = self._key(symbol, direction)
        if key in self._seen:
            return False
        self._seen[key] = now
        return True

    def release(self, symbol: str, direction: str) -> None:
        """Ishlov muvaffaqiyatsiz (masalan AI ishlamadi): qayta urinish mumkin."""
        self._seen.pop(self._key(symbol, direction), None)
