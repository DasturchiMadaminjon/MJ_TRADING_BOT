"""Intizom qoidalari (sof funksiyalar; bazaga/tarmoqqa bog'liq emas).

SMC darslik, risk boshqaruvi va psixologiya bo'limlari:

* "Kuniga 2 ta Stop-Loss bo'lsa savdoni to'xtat va sababini jurnalga yoz."
* "O'xshash juftliklarni (masalan EURUSD va GBPUSD) bir vaqtda ochma."

Sozlamalar (``settings.yaml`` -> ``risk:``), hammasi ixtiyoriy:

    risk:
      max_daily_losses: 2           # 0 = o'chiq
      correlation_mode: block       # block | warn | off
      correlation_window_hours: 24  # shu vaqtdan eski PENDING signal "ochiq" hisoblanmaydi
"""

import math
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, Iterable, List, Optional, Tuple

from utils.sessions import is_crypto_symbol

DEFAULT_MAX_DAILY_LOSSES = 2
DEFAULT_WINDOW_HOURS = 24.0


# ----------------------------------------------------------------------------------
# Kunlik zarar to'xtatgichi
# ----------------------------------------------------------------------------------


def _is_loss(result) -> bool:
    text = str(result or "").strip().upper()
    return text.startswith("LOSS") or text.startswith("SL")


def count_losses(rows) -> int:
    """Natijasi zarar bo'lgan signallar soni. Ro'yxat bo'lmasa yoki buzuq qator: e'tiborsiz."""
    if not isinstance(rows, (list, tuple)):
        return 0
    total = 0
    for item in rows:
        if isinstance(item, dict) and _is_loss(item.get("result")):
            total += 1
    return total


def _max_losses(cfg: Optional[Dict]) -> int:
    raw = ((cfg or {}).get("risk") or {}).get(
        "max_daily_losses", DEFAULT_MAX_DAILY_LOSSES
    )
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_MAX_DAILY_LOSSES
    if math.isnan(value) or value < 0:
        return DEFAULT_MAX_DAILY_LOSSES
    return int(value)


def daily_lock_verdict(rows, cfg: Optional[Dict] = None) -> Tuple[bool, int, str]:
    """(to'xtatilgan, bugungi zararlar soni, izoh). Limit 0 bo'lsa qoida o'chiq."""
    losses = count_losses(rows)
    limit = _max_losses(cfg)
    if limit <= 0 or losses < limit:
        return False, losses, ""
    note = (
        f"Bugun {losses} ta Stop-Loss (limit {limit}). Intizom qoidasi: yangi savdoga kirmang, "
        "nima uchun zarar bo'lganini jurnalga yozing va ertaga davom eting."
    )
    return True, losses, note


# ----------------------------------------------------------------------------------
# Korrelyatsiya
# ----------------------------------------------------------------------------------


def _split_symbol(symbol: str) -> Tuple[str, Optional[str]]:
    text = str(symbol or "").upper().strip()
    if "/" in text or "-" in text or "_" in text:
        parts = re.split(r"[/_-]", text)
        base = re.sub(r"[^A-Z]", "", parts[0])
        quote = re.sub(r"[^A-Z]", "", parts[1]) if len(parts) > 1 else None
        return base, quote or None
    letters = re.sub(r"[^A-Z]", "", text)
    if len(letters) >= 6:
        return letters[:3], letters[3:6]
    return letters, None


def currency_exposure(symbol: str, direction: str) -> Dict[str, int]:
    """Sof valyuta ekspozitsiyasi: BUY EUR/USD = {EUR: +1, USD: -1}. Kripto = bitta 'CRYPTO' omili."""
    sign = 1 if str(direction).strip().lower() == "buy" else -1
    if is_crypto_symbol(symbol):
        return {"CRYPTO": sign}
    base, quote = _split_symbol(symbol)
    if not base:
        return {}
    if not quote:
        return {base: sign}
    return {base: sign, quote: -sign}


def find_correlated(
    symbol: str, direction: str, open_list: Iterable[Tuple[str, str]]
) -> Optional[Dict]:
    """Yangi savdo bilan BIR TOMONLAMA umumiy valyuta ekspozitsiyasi bor ochiq savdo (yoki None).

    Teskari tomon (masalan BUY EURUSD + SELL GBPUSD) hedj hisoblanadi va to'siq emas.
    """
    new = currency_exposure(symbol, direction)
    for other_symbol, other_dir in open_list or []:
        old = currency_exposure(other_symbol, other_dir)
        shared = sorted(code for code, sign in new.items() if old.get(code) == sign)
        if shared:
            return {
                "symbol": other_symbol,
                "direction": str(other_dir).lower(),
                "shared": shared,
                "sides": {code: new[code] for code in shared},
            }
    return None


def _parse_time(raw) -> Optional[datetime]:
    if isinstance(raw, datetime):
        moment = raw
    else:
        try:
            moment = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def open_exposures(
    pending_rows,
    mt5_positions,
    window_hours: float = DEFAULT_WINDOW_HOURS,
    now: Optional[datetime] = None,
) -> List[Tuple[str, str]]:
    """Ochiq deb hisoblanadigan (simvol, yo'nalish) lar.

    * ``pending_rows``: ``db.get_pending_signals()`` qatorlari (id, symbol, direction, entry, sl, tp1,
      timestamp). ``window_hours`` dan eski signal "ochiq" emas (eskirgan). Vaqti o'qilmasa
      xavfsizlik uchun ochiq hisoblanadi.
    * ``mt5_positions``: ``mt5.get_open_positions()`` lug'atlari (symbol, type) — yoshiga qaramay.
    """
    now = now or datetime.now(timezone.utc)
    out: List[Tuple[str, str]] = []
    cutoff = now - timedelta(hours=float(window_hours))
    for item in pending_rows if isinstance(pending_rows, (list, tuple)) else []:
        if not isinstance(item, (list, tuple)) or len(item) < 7:
            continue
        symbol, direction, stamp = item[1], item[2], item[6]
        if not symbol or not direction:
            continue
        moment = _parse_time(stamp)
        if moment is not None and moment < cutoff:
            continue
        out.append((str(symbol), str(direction).lower()))
    for pos in mt5_positions if isinstance(mt5_positions, (list, tuple)) else []:
        if isinstance(pos, dict) and pos.get("symbol") and pos.get("type"):
            out.append((str(pos["symbol"]), str(pos["type"]).lower()))
    return out


def _mode(cfg: Optional[Dict]) -> str:
    text = (
        str(((cfg or {}).get("risk") or {}).get("correlation_mode") or "block")
        .strip()
        .lower()
    )
    return text if text in ("warn", "off") else "block"


def correlation_window_hours(cfg: Optional[Dict]) -> float:
    raw = ((cfg or {}).get("risk") or {}).get(
        "correlation_window_hours", DEFAULT_WINDOW_HOURS
    )
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return DEFAULT_WINDOW_HOURS
    return value if value > 0 and not math.isnan(value) else DEFAULT_WINDOW_HOURS


def correlation_verdict(
    symbol: str,
    direction: str,
    open_list: Iterable[Tuple[str, str]],
    cfg: Optional[Dict] = None,
) -> Tuple[bool, str]:
    """(ruxsat, izoh). 'off': doim (True, ''). 'warn': ruxsat + izoh. 'block' (sukut): rad."""
    mode = _mode(cfg)
    if mode == "off":
        return True, ""
    hit = find_correlated(symbol, direction, open_list)
    if hit is None:
        return True, ""
    sides = ", ".join(
        f"{code} ({'uzun' if hit['sides'][code] > 0 else 'qisqa'})"
        for code in hit["shared"]
    )
    note = (
        f"Korrelyatsiya: {hit['symbol']} ({hit['direction']}) allaqachon ochiq; "
        f"{symbol} bilan umumiy ekspozitsiya: {sides}. "
        "Risk qoidasi (kitobdagi korrelyatsiya bo'limiga tayanadi): o'xshash juftliklarni bir vaqtda ochmang."
    )
    return (mode == "warn"), note
