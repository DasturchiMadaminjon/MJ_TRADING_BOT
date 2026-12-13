"""SMC sessiyalar va Killzone moduli (Marcos Leitao 6-bob), v27.5 dan ko'chirilgan.

UTC vaqt bo'yicha:
- Osiyo diapazoni (likvidlik yig'iladi): 00:00 - 05:00
- London Killzone (Judas Swing):       07:00 - 10:00  (+10 sifat)
- New York Killzone (asosiy impuls):    12:00 - 15:00  (+10 sifat)
- NY Lunch (past likvidlik):            16:00 - 18:00  (-5 sifat, ehtiyot)

v27.5 ga nisbatan o'zgarishlar:
1. ``current_session`` qo'shildi: v27.5 ``bot.py`` uni import qilardi, lekin modulda
   yo'q edi (``ImportError``: bot umuman ishga tushmasdi).
2. ``detect_asian_range_sweep``: Osiyo diapazoni haqiqiy 00:00-05:00 UTC oynasidan
   olinadi (``detect_asian_sweep`` "oxirgi 20 sham"ni Osiyo deb hisoblaydi, lekin
   London/NY vaqtida u endi Osiyo emas). Eski funksiya mosligi uchun o'zgarishsiz.
"""

import math
from datetime import datetime, timezone
from typing import Dict, Optional

import pandas as pd

__all__ = [
    "get_session_info",
    "current_session",
    "detect_asian_sweep",
    "detect_asian_range_sweep",
    "ASIAN_START_HOUR",
    "ASIAN_END_HOUR",
]

ASIAN_START_HOUR = 0
ASIAN_END_HOUR = 5


def _as_utc(ts: Optional[datetime]) -> datetime:
    if ts is None:
        return datetime.now(timezone.utc)
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def get_session_info(ts: Optional[datetime] = None) -> Dict[str, object]:
    """Berilgan vaqt (UTC; naive = UTC) uchun sessiya va Killzone holati."""
    moment = _as_utc(ts)
    hour = moment.hour + moment.minute / 60.0

    if 7.0 <= hour < 10.0:
        return {
            "session": "London",
            "killzone": True,
            "quality_bonus": 10.0,
            "avoid": False,
        }
    if 12.0 <= hour < 15.0:
        return {
            "session": "New York",
            "killzone": True,
            "quality_bonus": 10.0,
            "avoid": False,
        }
    if ASIAN_START_HOUR <= hour < ASIAN_END_HOUR:
        return {
            "session": "Asian",
            "killzone": False,
            "quality_bonus": 0.0,
            "avoid": False,
        }
    if 16.0 <= hour < 18.0:
        return {
            "session": "NY Lunch",
            "killzone": False,
            "quality_bonus": -5.0,
            "avoid": True,
        }
    return {
        "session": "Off-Killzone",
        "killzone": False,
        "quality_bonus": 0.0,
        "avoid": False,
    }


def current_session(ts: Optional[datetime] = None) -> Dict[str, object]:
    """``get_session_info`` natijasi + ``name`` kaliti (v27.5 bot.py shuni kutadi)."""
    info = dict(get_session_info(ts))
    info["name"] = info["session"]
    return info


def _no_sweep() -> Dict[str, bool]:
    return {"swept_asian_high": False, "swept_asian_low": False}


def detect_asian_sweep(
    df: Optional[pd.DataFrame], asian_lookback: int = 20
) -> Dict[str, bool]:
    """Oldingi ``asian_lookback`` sham diapazoni likvidligi olinganmi (v27.5)."""
    res = _no_sweep()
    if df is None or len(df) < asian_lookback + 2:
        return res
    try:
        ref = df.iloc[-(asian_lookback + 1) : -1]
        curr = df.iloc[-1]
        high = float(ref["high"].max())
        low = float(ref["low"].min())
        if float(curr["high"]) > high and float(curr["close"]) < high:
            res["swept_asian_high"] = True
        if float(curr["low"]) < low and float(curr["close"]) > low:
            res["swept_asian_low"] = True
    except (KeyError, TypeError, ValueError):
        return _no_sweep()
    return res


def _utc_index(df: pd.DataFrame) -> Optional[pd.DatetimeIndex]:
    index = df.index
    if not isinstance(index, pd.DatetimeIndex):
        return None
    if index.tz is None:
        return index
    return index.tz_convert("UTC").tz_localize(None)


def detect_asian_range_sweep(
    df: Optional[pd.DataFrame], asian_lookback: int = 20
) -> Dict[str, object]:
    """Oxirgi sham kunining HAQIQIY Osiyo oynasi (00:00-05:00 UTC) bo'yicha sweep.

    Sweep: oxirgi sham Osiyo high/low dan o'tadi, lekin diapazon ichida yopiladi.
    Qaytaradi: swept_asian_high, swept_asian_low, formed (diapazon shakllandi),
    asian_high, asian_low. Oxirgi sham Osiyo oynasi ichida bo'lsa yoki oyna
    ma'lumotda yo'q bo'lsa ``formed=False`` va sweep yo'q. Indeks vaqt turida
    bo'lmasa, ``detect_asian_sweep`` (oxirgi ``asian_lookback`` sham) ishlatiladi.
    """
    res: Dict[str, object] = dict(
        _no_sweep(), formed=False, asian_high=None, asian_low=None
    )
    if df is None or len(df) < 2:
        return res
    stamps = _utc_index(df)
    if stamps is None:
        res.update(detect_asian_sweep(df, asian_lookback))
        return res
    try:
        last = stamps[-1]
        if ASIAN_START_HOUR <= last.hour < ASIAN_END_HOUR:
            return res  # diapazon hali shakllanyapti
        day_start = last.normalize() + pd.Timedelta(hours=ASIAN_START_HOUR)
        day_end = last.normalize() + pd.Timedelta(hours=ASIAN_END_HOUR)
        mask = (stamps >= day_start) & (stamps < day_end)
        window = df.loc[mask]
        if len(window) < 2:
            return res
        high = float(window["high"].max())
        low = float(window["low"].min())
        curr = df.iloc[-1]
        if not (math.isfinite(high) and math.isfinite(low)):
            return res
        res.update(formed=True, asian_high=high, asian_low=low)
        if float(curr["high"]) > high and float(curr["close"]) < high:
            res["swept_asian_high"] = True
        if float(curr["low"]) < low and float(curr["close"]) > low:
            res["swept_asian_low"] = True
    except (KeyError, TypeError, ValueError):
        return dict(_no_sweep(), formed=False, asian_high=None, asian_low=None)
    return res
