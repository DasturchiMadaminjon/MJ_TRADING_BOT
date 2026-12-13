"""Signal natijasi sham high/low bo'yicha (virtual monitor uchun).

Eski usul har 5 daqiqada oxirgi close ga qarardi: SL/TP ga soya (wick) bilan tegib
qaytgan narx o'tkazib yuborilardi. Bu yerda signal berilgandan keyingi har bir
shamning high/low i tekshiriladi.
"""

from typing import Optional, Tuple

import pandas as pd

WIN = "WIN (TP1)"
LOSS = "LOSS (SL)"


def _utc_index(df: pd.DataFrame) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(df.index)
    return idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")


def bars_since(df: Optional[pd.DataFrame], signal_time) -> Optional[pd.DataFrame]:
    """Signal vaqtidan KEYIN (yoki aynan o'sha daqiqada) ochilgan shamlar.

    Signal shamning o'rtasida berilgan bo'lsa, o'sha qisman sham tashlanadi:
    unda signaldan oldingi narx harakati ham bor. Naive indeks UTC deb olinadi.
    `signal_time` yo'q bo'lsa hamma shamlar qaytadi.
    """
    if df is None or df.empty or signal_time is None:
        return df
    ts = pd.Timestamp(signal_time)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    return df[_utc_index(df) >= ts]


def evaluate_outcome(
    side: str, sl: float, tp1: float, df: Optional[pd.DataFrame]
) -> Optional[str]:
    """Birinchi tegilgan daraja bo'yicha natija: 'WIN (TP1)', 'LOSS (SL)' yoki None.

    Bir shamning ichida ham SL, ham TP1 ga tegilgan bo'lsa, tartib noma'lum:
    konservativ ravishda LOSS deb olinadi. `high`/`low` bo'lmasa `close` ishlatiladi.
    """
    if df is None or len(df) == 0:
        return None
    highs = df["high"] if "high" in df.columns else df["close"]
    lows = df["low"] if "low" in df.columns else df["close"]
    buy = str(side).upper() == "BUY"
    for hi, lo in zip(highs.to_numpy(dtype=float), lows.to_numpy(dtype=float)):
        if hi != hi or lo != lo:  # NaN
            continue
        hit_tp = hi >= tp1 if buy else lo <= tp1
        hit_sl = lo <= sl if buy else hi >= sl
        if hit_sl:
            return LOSS
        if hit_tp:
            return WIN
    return None


def resolve_exit(
    side: str, sl: float, tp1: float, df: Optional[pd.DataFrame]
) -> Optional[Tuple[str, float]]:
    """Soya jurnali uchun natija: ('WIN', tp1) | ('LOSS', sl) | None (hali hal bo'lmagan).

    `evaluate_outcome` bilan bir xil qoida (sham high/low; bir shamda ikkalasi ham
    bo'lsa LOSS), lekin chiqish narxini ham qaytaradi: R = (chiqish - kirish)/|kirish - SL|.
    """
    result = evaluate_outcome(side, sl, tp1, df)
    if result == WIN:
        return "WIN", float(tp1)
    if result == LOSS:
        return "LOSS", float(sl)
    return None


def bars_needed(
    signal_time, now=None, bar_minutes: int = 15, lo: int = 4, hi: int = 500
) -> int:
    """Signal yoshiga yetadigan sham soni (so'rov `limit` i). Vaqt yo'q bo'lsa: 2."""
    if signal_time is None:
        return 2
    ts = pd.Timestamp(signal_time)
    ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
    now = pd.Timestamp.now(tz="UTC") if now is None else pd.Timestamp(now)
    now = now.tz_localize("UTC") if now.tzinfo is None else now.tz_convert("UTC")
    age_min = max(0.0, (now - ts).total_seconds() / 60.0)
    return int(min(hi, max(lo, age_min // bar_minutes + 3)))
