"""v27.6 soya jurnali: ``data/shadow_journal.jsonl`` (har qator = bitta JSON signal).

Bu eski/yengil format. Asosiy jurnal SQLite (``utils/shadow_journal.ShadowJournal``);
bu modul v27.6 dagi funksiyalarni bir xil nom va imzo bilan saqlaydi, shuning uchun
v27.6 skriptlari, testlari va allaqachon yig'ilgan ``.jsonl`` fayllar ishlayveradi:
``scripts/weekly_report.py --journal data/shadow_journal.jsonl``.

Qoidalar (v27.6 bilan bir xil)
    * R = (chiqish - kirish) / |kirish - SL|; SELL uchun ishora teskari.
    * Yopiq: status WIN | LOSS | BE va ``result_r`` bor. OPEN statistikaga kirmaydi.
    * Expectancy = p*W - (1-p)*L;  Profit Factor = jami yutuq / jami zarar (zarar yo'q
      bo'lsa ``inf``, yutuq ham yo'q bo'lsa 0).

Qo'shimcha xavfsizlik (v27.6 da yo'q edi)
    * narx maydonlari chekli son bo'lishi shart (NaN/inf/matn -> ValueError, hech narsa
      yozilmaydi); chekli bo'lmagan natija R ga aylanmaydi (0.0);
    * qayta yozish atomik (vaqtinchalik fayl + os.replace), buzuq qatorlar o'tkaziladi;
    * CSV matn kataklari formula belgisi (= + - @) bilan boshlanmaydi.
"""

import csv
import json
import math
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

DEFAULT_JOURNAL_PATH = "data/shadow_journal.jsonl"

_LOCK = threading.Lock()
_CLOSED = ("WIN", "LOSS", "BE")
_DIRECTIONS = ("BUY", "SELL")
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

_GROUP_HEADER = (
    "group",
    "total_signals",
    "closed_count",
    "wins",
    "losses",
    "win_rate_pct",
    "avg_r",
    "expectancy_r",
    "profit_factor",
    "net_r",
    "max_drawdown_r",
    "max_loss_streak",
)
_ENTRY_HEADER = (
    "id",
    "timestamp_utc",
    "symbol",
    "direction",
    "timeframe",
    "ai_verdict",
    "quality_score",
    "session",
    "entry",
    "sl",
    "tp1",
    "slippage_pips",
    "status",
    "result_r",
)


def _finite(value: Any) -> Optional[float]:
    """Chekli son yoki None (NaN, inf, matn, None)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _required_price(name: str, value: Any) -> float:
    number = _finite(value)
    if number is None:
        raise ValueError(f"{name}: chekli son kerak ({value!r} berildi)")
    return number


def _optional_price(name: str, value: Any) -> Optional[float]:
    return None if value is None else _required_price(name, value)


def compute_r_multiple(
    direction: str, entry: float, sl: float, exit_price: float
) -> float:
    """Bitim natijasini R birligida hisoblaydi (1R = |entry - sl|).

    Risk nol yoki biror qiymat chekli bo'lmasa 0.0.
    """
    e, s, x = _finite(entry), _finite(sl), _finite(exit_price)
    if e is None or s is None or x is None:
        return 0.0
    risk = abs(e - s)
    if risk <= 0:
        return 0.0
    is_buy = str(direction).strip().upper() == "BUY"
    pnl = (x - e) if is_buy else (e - x)
    return round(pnl / risk, 4)


def _normalize_verdict(verdict: Optional[str]) -> str:
    v = str(verdict or "").strip().upper()
    if v in ("APPROVE", "APPROVED", "OK"):
        return "APPROVE"
    if v in ("REJECT", "REJECTED"):
        return "REJECT"
    return "NO_AI"


def record_signal(
    symbol: str,
    direction: str,
    timeframe: str,
    entry: float,
    sl: float,
    tp1: float,
    tp2: Optional[float] = None,
    ai_verdict: str = "APPROVE",
    quality_score: float = 0.0,
    session: str = "",
    expected_entry: Optional[float] = None,
    actual_fill: Optional[float] = None,
    slippage_pips: float = 0.0,
    journal_path: str = DEFAULT_JOURNAL_PATH,
    timestamp_utc: Optional[str] = None,
) -> Dict[str, Any]:
    """Yangi signalni JSONL jurnaliga qo'shadi va yozuvni qaytaradi.

    Raises:
        ValueError: narx maydoni chekli son emas yoki yo'nalish BUY/SELL emas.
    """
    side = str(direction).strip().upper()
    if side not in _DIRECTIONS:
        raise ValueError(f"direction: BUY yoki SELL kerak ({direction!r} berildi)")
    entry_f = _required_price("entry", entry)
    rec = {
        "id": uuid.uuid4().hex[:12],
        "timestamp_utc": timestamp_utc or datetime.now(timezone.utc).isoformat(),
        "symbol": str(symbol),
        "direction": side,
        "timeframe": str(timeframe),
        "entry": entry_f,
        "sl": _required_price("sl", sl),
        "tp1": _required_price("tp1", tp1),
        "tp2": _optional_price("tp2", tp2),
        "ai_verdict": _normalize_verdict(ai_verdict),
        "quality_score": _finite(quality_score) or 0.0,
        "session": str(session or ""),
        "expected_entry": (
            entry_f
            if expected_entry is None
            else _required_price("expected_entry", expected_entry)
        ),
        "actual_fill": _optional_price("actual_fill", actual_fill),
        "slippage_pips": _finite(slippage_pips) or 0.0,
        "status": "OPEN",
        "result_r": None,
        "closed_at_utc": None,
    }
    path = Path(journal_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    with _LOCK:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)
    return rec


def _read_entries(path: Path) -> List[Dict[str, Any]]:
    """Qulfsiz o'qish: bo'sh va buzuq qatorlar, JSON obyekt bo'lmaganlari tashlanadi."""
    if not path.exists():
        return []
    entries: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            entries.append(item)
    return entries


def load_entries(journal_path: str = DEFAULT_JOURNAL_PATH) -> List[Dict[str, Any]]:
    """Jurnaldagi hamma yozuvlar (fayl yo'q bo'lsa bo'sh ro'yxat)."""
    with _LOCK:
        return _read_entries(Path(journal_path))


def _rewrite_entries(entries: List[Dict[str, Any]], journal_path: str) -> None:
    """Jurnalni atomik qayta yozadi (vaqtinchalik fayl -> os.replace)."""
    path = Path(journal_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".journal_", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            for item in entries:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)


def _normalize_status(status: Any) -> str:
    norm = str(status).strip().upper()
    if norm.startswith("WIN"):
        return "WIN"
    if norm.startswith("LOSS"):
        return "LOSS"
    return norm


def update_entry_outcome(
    entry_id: str,
    status: str,
    exit_price: Optional[float] = None,
    result_r: Optional[float] = None,
    journal_path: str = DEFAULT_JOURNAL_PATH,
) -> bool:
    """Ochiq yozuvni natija (WIN / LOSS / BE ...) va R-birlik bilan yangilaydi.

    ``result_r`` berilmasa ``exit_price`` dan hisoblanadi; ikkalasi yo'q bo'lsa 0.0R.
    Yozuv topilmasa yoki ``exit_price`` / ``result_r`` chekli son bo'lmasa False
    (jurnal o'zgarmaydi).
    """
    norm_status = _normalize_status(status)
    with _LOCK:
        path = Path(journal_path)
        entries = _read_entries(path)
        target = next((e for e in entries if e.get("id") == entry_id), None)
        if target is None:
            return False
        if exit_price is not None and _finite(exit_price) is None:
            return False
        if result_r is None and exit_price is not None:
            result_r = compute_r_multiple(
                target.get("direction", ""),
                target.get("entry"),
                target.get("sl"),
                exit_price,
            )
        if result_r is None:
            final_r = 0.0
        else:
            final_r = _finite(result_r)
            if final_r is None:
                return False
        target["status"] = norm_status
        target["result_r"] = round(final_r, 4)
        target["closed_at_utc"] = datetime.now(timezone.utc).isoformat()
        _rewrite_entries(entries, str(path))
        return True


def _closed_r_values(items: Iterable[Dict[str, Any]]) -> List[float]:
    values: List[float] = []
    for item in items:
        if item.get("status") not in _CLOSED:
            continue
        value = _finite(item.get("result_r"))
        if value is not None:
            values.append(value)
    return values


def summarize_group(entries: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """R-statistika, Expectancy va Profit Factor (yopiq yozuvlar bo'yicha)."""
    items = list(entries)
    r_vals = _closed_r_values(items)
    wins = [r for r in r_vals if r > 0]
    losses = [abs(r) for r in r_vals if r < 0]

    closed_n = len(r_vals)
    win_rate = (len(wins) / closed_n) if closed_n else 0.0
    avg_win = (sum(wins) / len(wins)) if wins else 0.0
    avg_loss = (sum(losses) / len(losses)) if losses else 0.0
    expectancy = (
        (win_rate * avg_win) - ((1.0 - win_rate) * avg_loss) if closed_n else 0.0
    )
    avg_r = (sum(r_vals) / closed_n) if closed_n else 0.0

    gross_win, gross_loss = sum(wins), sum(losses)
    if gross_loss > 0:
        profit_factor = round(gross_win / gross_loss, 3)
    elif gross_win > 0:
        profit_factor = float("inf")
    else:
        profit_factor = 0.0

    equity = peak = max_dd = 0.0
    streak = max_streak = 0
    for r in r_vals:
        equity += r
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
        if r < 0:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0

    return {
        "total_signals": len(items),
        "closed_count": closed_n,
        "open_count": len(items) - closed_n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(win_rate * 100.0, 2),
        "avg_r": round(avg_r, 4),
        "expectancy_r": round(expectancy, 4),
        "profit_factor": profit_factor,
        "net_r": round(sum(r_vals), 4),
        "max_drawdown_r": round(max_dd, 4),
        "max_loss_streak": max_streak,
    }


def summarize_journal(entries: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """ALL, APPROVE va REJECT guruhlari bo'yicha solishtirma hisobot."""
    items = list(entries)
    return {
        "ALL": summarize_group(items),
        "APPROVE": summarize_group(
            e for e in items if e.get("ai_verdict") == "APPROVE"
        ),
        "REJECT": summarize_group(e for e in items if e.get("ai_verdict") == "REJECT"),
    }


def _csv_safe(value: Any) -> Any:
    """Matn katagi formula belgisi bilan boshlansa, oldiga ' qo'yadi (Excel/Sheets)."""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


def export_weekly_csv(
    entries: Iterable[Dict[str, Any]], csv_path: str = "data/weekly_report.csv"
) -> str:
    """Guruh xulosasi va hamma yozuvlarni CSV ga eksport qiladi (yo'lni qaytaradi)."""
    items = list(entries)
    summary = summarize_journal(items)
    out = Path(csv_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(_GROUP_HEADER)
        for group in ("ALL", "APPROVE", "REJECT"):
            stats = summary[group]
            writer.writerow([group] + [stats[name] for name in _GROUP_HEADER[1:]])
        writer.writerow([])
        writer.writerow(_ENTRY_HEADER)
        for item in items:
            writer.writerow([_csv_safe(item.get(name)) for name in _ENTRY_HEADER])
    return str(out)
