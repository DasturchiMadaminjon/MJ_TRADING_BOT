"""SMC Sessiyalar va Killzone moduli (Marcos Leitao 6-bob).

UTC vaqt bo'yicha asosiy sessiyalar va Killzone oraliqlari:
- Asian Range (To'plash / Likvidlik yaratish): 00:00 - 05:00 UTC
- London Killzone (Judas Swing / Manipulyatsiya): 07:00 - 10:00 UTC
- New York Killzone (Asosiy likvidlik va impuls): 12:00 - 15:00 UTC
- NY Lunch (Past likvidlik / ehtiyot vaqti): 16:00 - 18:00 UTC
"""

from datetime import datetime, timezone
from typing import Dict, Optional, Tuple
import pandas as pd


def get_session_info(ts: Optional[datetime] = None) -> Dict[str, object]:
    """Berilgan UTC vaqt uchun sessiya va Killzone holatini qaytaradi."""
    if ts is None:
        ts = datetime.now(timezone.utc)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    else:
        ts = ts.astimezone(timezone.utc)

    hour = ts.hour + ts.minute / 60.0

    if 7.0 <= hour < 10.0:
        return {"session": "London", "killzone": True, "quality_bonus": 10.0, "avoid": False}
    if 12.0 <= hour < 15.0:
        return {"session": "New York", "killzone": True, "quality_bonus": 10.0, "avoid": False}
    if 0.0 <= hour < 5.0:
        return {"session": "Asian", "killzone": False, "quality_bonus": 0.0, "avoid": False}
    if 16.0 <= hour < 18.0:
        return {"session": "NY Lunch", "killzone": False, "quality_bonus": -5.0, "avoid": True}
    return {"session": "Off-Killzone", "killzone": False, "quality_bonus": 0.0, "avoid": False}


def detect_asian_sweep(df: pd.DataFrame, asian_lookback: int = 20) -> Dict[str, bool]:
    """Osiyo diapazoni (Asian High/Low) likvidligi olinganini tekshiradi (Judas Swing)."""
    res = {"swept_asian_high": False, "swept_asian_low": False}
    if df is None or len(df) < asian_lookback + 2:
        return res

    ref = df.iloc[-(asian_lookback + 1):-1]
    curr = df.iloc[-1]
    asian_high = float(ref["high"].max())
    asian_low = float(ref["low"].min())

    if float(curr["high"]) > asian_high and float(curr["close"]) < asian_high:
        res["swept_asian_high"] = True
    if float(curr["low"]) < asian_low and float(curr["close"]) > asian_low:
        res["swept_asian_low"] = True
    return res


def current_session():
    return None