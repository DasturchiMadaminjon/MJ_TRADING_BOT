"""Psixologiya va FOMO himoyasi (Marcos Leitao 13-bob + Simple Trading Book), v27.5 dan.

Qoidalar:
1. Ketma-ket ``max_consecutive_losses`` (2) zarar -> savdoni vaqtincha to'xtatish.
2. FOMO: narx kirish zonasidan ``max_chase_atr`` (1.5) ATR dan ko'p uzoqlashgan bo'lsa,
   kechikkan kirishni rad etish.
3. Overtrading: kuniga ``max_daily_trades`` (6) dan ortiq signal yo'q.

v27.5 ga nisbatan o'zgarishlar (v27.5 da ``loss_streak`` faqat g'alaba bilan
nollanardi, ya'ni bot ertasiga ham bloklangan qolardi; FOMO/overtrading parametrlari
esa hech qayerda ishlatilmasdi):
- ``loss_streak_from_rows``: seriya ``streak_window_hours`` (12 soat) oynasi bilan
  cheklanadi;
- ``chasing_atr``: FOMO masofasi Fibo kirish zonasidan ATR birligida hisoblanadi;
- ``psychology_settings`` / ``psychology_verdict``: ``risk.psychology`` sozlamasi,
  rejimlar off | warn | block (standart ``warn``: signalni o'zgartirmaydi,
  faqat ogohlantiradi).

Sozlama (settings.yaml)::

    risk:
      psychology:
        mode: warn                  # off | warn | block
        max_consecutive_losses: 2   # 0 = o'chiq
        streak_window_hours: 12
        max_daily_trades: 6         # 0 = o'chiq
        max_chase_atr: 1.5          # 0 = o'chiq
"""

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from utils.discipline import _is_loss

__all__ = [
    "check_trading_psychology",
    "chasing_atr",
    "loss_streak_from_rows",
    "daily_trade_count",
    "psychology_settings",
    "psychology_verdict",
    "DEFAULTS",
]

DEFAULTS: Dict[str, Any] = {
    "mode": "warn",
    "max_consecutive_losses": 2,
    "streak_window_hours": 12.0,
    "max_daily_trades": 6,
    "max_chase_atr": 1.5,
}
MODES = ("off", "warn", "block")
_NEUTRAL = ("PENDING", "SKIP")  # natijasi hali yo'q / hisobga kirmaydi


def check_trading_psychology(
    loss_streak: int = 0,
    daily_trades: int = 0,
    max_consecutive_losses: int = 2,
    max_daily_trades: int = 6,
    chasing_atr: float = 0.0,
    max_chase_atr: float = 1.5,
) -> Tuple[bool, str]:
    """Savdoga kirishdan oldin psixologik va intizom tekshiruvi: (ruxsat, sabab).

    Tartib: zarar seriyasi -> overtrading -> FOMO. Limit 0 bo'lsa, qoida o'chiq.
    """
    if max_consecutive_losses > 0 and loss_streak >= max_consecutive_losses:
        return (
            False,
            f"Psixologik tanaffus: ketma-ket {loss_streak} ta zarar "
            f"(limit: {max_consecutive_losses}). Xatolarni tahlil qiling.",
        )
    if max_daily_trades > 0 and daily_trades >= max_daily_trades:
        return (
            False,
            f"Overtrading himoyasi: kunlik {daily_trades} ta savdo "
            f"limitiga yetildi ({max_daily_trades}).",
        )
    if max_chase_atr > 0 and chasing_atr > max_chase_atr:
        return (
            False,
            f"FOMO himoyasi: narx kirish zonasidan {chasing_atr:.2f} ATR "
            f"uzoqlashgan (maks: {max_chase_atr:g}).",
        )
    return True, "Psixologik holat va intizom me'yorda."


def _finite(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def chasing_atr(
    direction: str, price: float, levels: Optional[Dict[str, float]], atr: float
) -> float:
    """Narx Fibo kirish zonasidan qancha ATR uzoqlashgani (zona ichida/orqasida 0.0).

    BUY: ``price - entry_max`` (narx zonadan yuqorida); SELL: ``entry_min - price``.
    Noto'g'ri kirish (ATR<=0, zona yo'q, NaN, noma'lum yo'nalish) -> 0.0.
    """
    px, vol = _finite(price), _finite(atr)
    if px is None or vol is None or vol <= 0 or not isinstance(levels, dict):
        return 0.0
    side = str(direction).lower()
    if side == "buy":
        edge = _finite(levels.get("entry_max"))
        gap = None if edge is None else px - edge
    elif side == "sell":
        edge = _finite(levels.get("entry_min"))
        gap = None if edge is None else edge - px
    else:
        return 0.0
    if gap is None or gap <= 0:
        return 0.0
    return gap / vol


def _parse_time(value: Any) -> Optional[datetime]:
    text = str(value or "").strip().replace("Z", "+00:00")
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _closed_rows(rows: Any) -> List[Tuple[datetime, bool]]:
    """(vaqt, zarar_mi) ro'yxati, vaqt o'sish tartibida. Buzuq qatorlar tashlanadi."""
    out: List[Tuple[datetime, bool]] = []
    if not isinstance(rows, (list, tuple)):
        return out
    for item in rows:
        if not isinstance(item, dict):
            continue
        result = str(item.get("result") or "").strip().upper()
        if not result or result.startswith(_NEUTRAL):
            continue
        moment = _parse_time(item.get("time"))
        if moment is None:
            continue
        out.append((moment, _is_loss(result)))
    out.sort(key=lambda pair: pair[0])
    return out


def loss_streak_from_rows(rows: Any, now: datetime, window_hours: float = 12.0) -> int:
    """Oxirgi yopilgan signallardan ketma-ket zararlar soni (vaqt bo'yicha cheklangan).

    ``window_hours`` dan eski signallar hisobga olinmaydi: seriya vaqt o'tishi bilan
    ham nollanadi (v27.5 da faqat g'alaba nollardi). PENDING/SKIP e'tiborsiz.
    """
    hours = _finite(window_hours)
    if hours is None or hours <= 0:
        hours = DEFAULTS["streak_window_hours"]
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    start = now - timedelta(hours=hours)
    streak = 0
    for moment, is_loss in reversed(_closed_rows(rows)):
        if moment < start:
            break
        if not is_loss:
            break
        streak += 1
    return streak


def daily_trade_count(rows: Any) -> int:
    """Bugungi signallar soni (SKIP hisobga kirmaydi; PENDING kiradi)."""
    if not isinstance(rows, (list, tuple)):
        return 0
    total = 0
    for item in rows:
        if not isinstance(item, dict):
            continue
        if str(item.get("result") or "").strip().upper().startswith("SKIP"):
            continue
        total += 1
    return total


def _count(raw: Any, default: int) -> int:
    value = _finite(raw)
    if value is None or value < 0:
        return default
    return int(value)


def _positive_float(raw: Any, default: float, allow_zero: bool) -> float:
    value = _finite(raw)
    if value is None or value < 0 or (value == 0 and not allow_zero):
        return default
    return float(value)


def psychology_settings(cfg: Optional[Dict]) -> Dict[str, Any]:
    """``risk.psychology`` ni tekshirilgan lug'atga aylantiradi (buzuq -> standart)."""
    out = dict(DEFAULTS)
    risk = cfg.get("risk") if isinstance(cfg, dict) else None
    raw = risk.get("psychology") if isinstance(risk, dict) else None
    if isinstance(raw, str):
        raw = {"mode": raw}
    if not isinstance(raw, dict):
        return out
    mode = str(raw.get("mode", out["mode"])).strip().lower()
    out["mode"] = mode if mode in MODES else DEFAULTS["mode"]
    out["max_consecutive_losses"] = _count(
        raw.get("max_consecutive_losses"), DEFAULTS["max_consecutive_losses"]
    )
    out["max_daily_trades"] = _count(
        raw.get("max_daily_trades"), DEFAULTS["max_daily_trades"]
    )
    out["streak_window_hours"] = _positive_float(
        raw.get("streak_window_hours"),
        DEFAULTS["streak_window_hours"],
        allow_zero=False,
    )
    out["max_chase_atr"] = _positive_float(
        raw.get("max_chase_atr"), DEFAULTS["max_chase_atr"], allow_zero=True
    )
    return out


def psychology_verdict(
    settings: Dict[str, Any], streak: int, daily_trades: int, chasing: float
) -> Tuple[str, str, str]:
    """(holat, izoh, qisqa_belgi): holat = off | ok | warn | block."""
    mode = settings.get("mode", DEFAULTS["mode"])
    if mode == "off":
        return "off", "", ""
    allowed, note = check_trading_psychology(
        loss_streak=streak,
        daily_trades=daily_trades,
        max_consecutive_losses=settings["max_consecutive_losses"],
        max_daily_trades=settings["max_daily_trades"],
        chasing_atr=chasing,
        max_chase_atr=settings["max_chase_atr"],
    )
    if allowed:
        return "ok", "", ""
    if note.startswith("Psixologik"):
        tag = f"⚠ {streak} ta zarar ketma-ket"
    elif note.startswith("Overtrading"):
        tag = f"⚠ Overtrading {daily_trades}/{settings['max_daily_trades']}"
    else:
        tag = f"⚠ FOMO {chasing:.1f} ATR"
    return ("block" if mode == "block" else "warn"), note, tag
