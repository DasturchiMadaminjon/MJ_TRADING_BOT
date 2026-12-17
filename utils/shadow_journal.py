"""Soya rejimi (Shadow Mode) va R-birlikdagi statistika jurnali.

Har bir signal (AI APPROVE ham, AI REJECT ham) ``data/shadow_journal.jsonl`` ga
yoziladi, virtual natijasi R birligida baholanadi va ``APPROVE`` vs ``REJECT``
guruhlari bo'yicha expectancy ($E = p \\cdot W - (1 - p) \\cdot L$) hisoblanadi.
"""

import csv
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

DEFAULT_JOURNAL_PATH = "data/shadow_journal.jsonl"
_LOCK = threading.Lock()


def compute_r_multiple(
    direction: str, entry: float, sl: float, exit_price: float
) -> float:
    """Bitim natijasini R birligida hisoblaydi (1R = |entry - sl|)."""
    risk = abs(float(entry) - float(sl))
    if risk <= 0:
        return 0.0
    is_buy = str(direction).strip().upper() == "BUY"
    pnl = (float(exit_price) - float(entry)) if is_buy else (float(entry) - float(exit_price))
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
) -> Dict:
    """Yangi signalni soya jurnaliga qo'shadi va yozuvni qaytaradi."""
    rec = {
        "id": uuid.uuid4().hex[:12],
        "timestamp_utc": timestamp_utc or datetime.now(timezone.utc).isoformat(),
        "symbol": str(symbol),
        "direction": str(direction).upper(),
        "timeframe": str(timeframe),
        "entry": float(entry),
        "sl": float(sl),
        "tp1": float(tp1),
        "tp2": float(tp2) if tp2 is not None else None,
        "ai_verdict": _normalize_verdict(ai_verdict),
        "quality_score": float(quality_score or 0.0),
        "session": str(session or ""),
        "expected_entry": float(expected_entry if expected_entry is not None else entry),
        "actual_fill": float(actual_fill) if actual_fill is not None else None,
        "slippage_pips": float(slippage_pips or 0.0),
        "status": "OPEN",
        "result_r": None,
        "closed_at_utc": None,
    }
    path = Path(journal_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def load_entries(journal_path: str = DEFAULT_JOURNAL_PATH) -> List[Dict]:
    path = Path(journal_path)
    if not path.exists():
        return []
    entries: List[Dict] = []
    with _LOCK:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


def _rewrite_entries(entries: List[Dict], journal_path: str) -> None:
    path = Path(journal_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for item in entries:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def update_entry_outcome(
    entry_id: str,
    status: str,
    exit_price: Optional[float] = None,
    result_r: Optional[float] = None,
    journal_path: str = DEFAULT_JOURNAL_PATH,
) -> bool:
    """Ochiq soya yozuvini natija (WIN / LOSS / BE) va R-birlik bilan yangilaydi."""
    norm_status = str(status).strip().upper()
    if norm_status.startswith("WIN"):
        norm_status = "WIN"
    elif norm_status.startswith("LOSS"):
        norm_status = "LOSS"
    elif norm_status == "BE":
        norm_status = "BE"

    with _LOCK:
        path = Path(journal_path)
        if not path.exists():
            return False
        entries = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    entries.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        updated = False
        for item in entries:
            if item.get("id") == entry_id:
                if result_r is None and exit_price is not None:
                    result_r = compute_r_multiple(
                        item["direction"], item["entry"], item["sl"], exit_price
                    )
                item["status"] = norm_status
                item["result_r"] = round(float(result_r), 4) if result_r is not None else 0.0
                item["closed_at_utc"] = datetime.now(timezone.utc).isoformat()
                updated = True
                break
        if updated:
            _rewrite_entries(entries, journal_path)
        return updated


def summarize_group(entries: Iterable[Dict]) -> Dict:
    """Berilgan yozuvlar ro'yxati bo'yicha R-statistika, Expectancy va PF hisoblaydi."""
    items = list(entries)
    closed = [
        e for e in items
        if e.get("status") in ("WIN", "LOSS", "BE") and e.get("result_r") is not None
    ]
    r_vals = [float(e["result_r"]) for e in closed]
    wins = [r for r in r_vals if r > 0]
    losses = [abs(r) for r in r_vals if r < 0]

    closed_n = len(r_vals)
    win_rate = (len(wins) / closed_n) if closed_n else 0.0
    avg_win = (sum(wins) / len(wins)) if wins else 0.0
    avg_loss = (sum(losses) / len(losses)) if losses else 0.0
    expectancy = (win_rate * avg_win) - ((1.0 - win_rate) * avg_loss) if closed_n else 0.0
    avg_r = (sum(r_vals) / closed_n) if closed_n else 0.0

    gross_win = sum(wins)
    gross_loss = sum(losses)
    if gross_loss > 0:
        pf = round(gross_win / gross_loss, 3)
    elif gross_win > 0:
        pf = float("inf")
    else:
        pf = 0.0

    # Max Drawdown (R) va ketma-ket zararlar soni
    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    streak = 0
    max_streak = 0
    for r in r_vals:
        eq += r
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd
        if r < 0:
            streak += 1
            if streak > max_streak:
                max_streak = streak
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
        "profit_factor": pf,
        "net_r": round(sum(r_vals), 4),
        "max_drawdown_r": round(max_dd, 4),
        "max_loss_streak": max_streak,
    }


def summarize_journal(entries: Iterable[Dict]) -> Dict[str, Dict]:
    """ALL, APPROVE va REJECT guruhlari bo'yicha solishtirma hisobot."""
    items = list(entries)
    return {
        "ALL": summarize_group(items),
        "APPROVE": summarize_group(e for e in items if e.get("ai_verdict") == "APPROVE"),
        "REJECT": summarize_group(e for e in items if e.get("ai_verdict") == "REJECT"),
    }


def export_weekly_csv(
    entries: Iterable[Dict], csv_path: str = "data/weekly_report.csv"
) -> str:
    """Jurnal va guruh xulosasini CSV faylga eksport qiladi."""
    items = list(entries)
    summary = summarize_journal(items)
    out = Path(csv_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow([
            "group", "total_signals", "closed_count", "wins", "losses",
            "win_rate_pct", "avg_r", "expectancy_r", "profit_factor",
            "net_r", "max_drawdown_r", "max_loss_streak",
        ])
        for grp in ("ALL", "APPROVE", "REJECT"):
            s = summary[grp]
            writer.writerow([
                grp, s["total_signals"], s["closed_count"], s["wins"], s["losses"],
                s["win_rate_pct"], s["avg_r"], s["expectancy_r"], s["profit_factor"],
                s["net_r"], s["max_drawdown_r"], s["max_loss_streak"],
            ])
        writer.writerow([])
        writer.writerow([
            "id", "timestamp_utc", "symbol", "direction", "timeframe",
            "ai_verdict", "quality_score", "session", "entry", "sl", "tp1",
            "slippage_pips", "status", "result_r",
        ])
        for e in items:
            writer.writerow([
                e.get("id"), e.get("timestamp_utc"), e.get("symbol"),
                e.get("direction"), e.get("timeframe"), e.get("ai_verdict"),
                e.get("quality_score"), e.get("session"), e.get("entry"),
                e.get("sl"), e.get("tp1"), e.get("slippage_pips"),
                e.get("status"), e.get("result_r"),
            ])
    return str(out)
