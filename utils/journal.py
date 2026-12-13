"""Savdo jurnali: signallar tarixini CSV ga chiqarish va qisqa xulosa (sof funksiyalar).

Kitob: "barcha savdolarni jurnalga yozing; ketma-ket 2 ta SL dan keyin sababini yozing".
Bot jurnalni o'zi to'ldirmaydi (sababni faqat trader biladi): u har signalning sessiyasini,
natijasini va R ini yozadi, "Izoh" ustuni esa bo'sh qoladi va traderga to'ldirish uchun beriladi.
"""

import argparse
import csv
import os
from datetime import datetime, timezone
from typing import Callable, Dict, Iterable, List, Optional, Sequence

from utils.sessions import classify_session

HEADERS = [
    "ID",
    "Sana",
    "Soat (UZT)",
    "Simvol",
    "Yo'nalish",
    "Kirish",
    "SL",
    "TP1",
    "Sifat",
    "Asos",
    "Sessiya",
    "Natija",
    "R",
    "Izoh",
]


def _safe(value) -> str:
    """Jadval dasturida formula bo'lib ketmasligi uchun (=, +, -, @ bilan boshlansa)."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def _result_class(result) -> str:
    text = str(result or "").strip().upper()
    if text.startswith("WIN") or text.startswith("TP"):
        return "WIN"
    if text.startswith("LOSS") or text.startswith("SL"):
        return "LOSS"
    if text.startswith("SKIP"):
        return "SKIP"
    if text == "PENDING":
        return "PENDING"
    return "OTHER"


def _number(raw) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def build_rows(entries: Iterable, cfg: Dict) -> List[Dict]:
    """``db.get_signal_journal()`` yozuvlaridan CSV qatorlari. Lug'at bo'lmagan yozuv tashlanadi."""
    rows: List[Dict] = []
    for item in entries or []:
        if not isinstance(item, dict):
            continue
        stamp = str(item.get("time") or "")
        label, uzt, kill, date = "", "", False, ""
        try:
            moment = datetime.strptime(stamp[:16], "%Y-%m-%d %H:%M").replace(
                tzinfo=timezone.utc
            )
            info = classify_session(
                moment, {"session": (cfg or {}).get("session") or {}}
            )
            label, uzt, kill, date = (
                info["label"],
                info["uzt"],
                info["in_killzone"],
                stamp[:10],
            )
        except ValueError:
            pass
        rows.append(
            {
                "ID": item.get("id", ""),
                "Sana": date,
                "Soat (UZT)": uzt,
                "Simvol": _safe(item.get("symbol")),
                "Yo'nalish": _safe(item.get("direction")),
                "Kirish": item.get("entry", ""),
                "SL": item.get("sl", ""),
                "TP1": item.get("tp1", ""),
                "Sifat": item.get("quality", ""),
                "Asos": _safe(item.get("reason")),
                "Sessiya": label,
                "Natija": _safe(item.get("result")),
                "R": _number(item.get("realized_pnl")),
                "Izoh": "",
                "_killzone": bool(kill),
            }
        )
    return rows


def _bucket(rows: List[Dict]) -> Dict:
    wins = sum(1 for r in rows if _result_class(r["Natija"]) == "WIN")
    losses = sum(1 for r in rows if _result_class(r["Natija"]) == "LOSS")
    closed = wins + losses
    return {
        "wins": wins,
        "losses": losses,
        "winrate": round(wins / closed * 100, 1) if closed else 0.0,
    }


def summarize(rows: List[Dict]) -> Dict:
    """Qisqa xulosa: jami, yutuq/zarar, winrate, R yig'indisi va killzone ichi/tashqarisi."""
    base = _bucket(rows)
    closed_r = [r["R"] for r in rows if _result_class(r["Natija"]) in ("WIN", "LOSS")]
    return {
        "total": len(rows),
        "wins": base["wins"],
        "losses": base["losses"],
        "pending": sum(1 for r in rows if _result_class(r["Natija"]) == "PENDING"),
        "skipped": sum(1 for r in rows if _result_class(r["Natija"]) == "SKIP"),
        "winrate": base["winrate"],
        "total_r": round(sum(closed_r), 2),
        "killzone": _bucket([r for r in rows if r["_killzone"]]),
        "outside": _bucket([r for r in rows if not r["_killzone"]]),
    }


def export_csv(path: str, rows: List[Dict]) -> str:
    """CSV (UTF-8 BOM: Excel to'g'ri ochadi). Ustunlar sarlavhasi qator bo'lmasa ham yoziladi."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=HEADERS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # traceback o'rniga qisqa xabar
        raise ValueError(message)


def main(
    argv: Sequence[str],
    db,
    cfg: Optional[Dict] = None,
    out: Callable[[str], None] = print,
) -> int:
    """``python scripts/export_journal.py [--days 30] [--out logs/journal_YYYYMMDD.csv]``."""
    parser = _Parser(prog="export_journal", add_help=False)
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--out", default=None)
    try:
        args = parser.parse_args(list(argv))
        if args.days < 1:
            raise ValueError("--days kamida 1 bo'lsin")
    except (ValueError, SystemExit) as exc:
        out(
            f"Xato: {exc}. Foydalanish: python scripts/export_journal.py [--days 30] [--out fayl.csv]"
        )
        return 2

    rows = build_rows(db.get_signal_journal(days=args.days), cfg or {})
    path = args.out or os.path.join(
        "logs", f"journal_{datetime.now(timezone.utc).strftime('%Y%m%d')}.csv"
    )
    export_csv(path, rows)
    s = summarize(rows)
    out(
        f"Jami: {s['total']} | Yutuq: {s['wins']} | Zarar: {s['losses']} | "
        f"Kutilmoqda: {s['pending']} | O'tkazilgan: {s['skipped']}"
    )
    out(f"Winrate: {s['winrate']}% | Jami R: {s['total_r']}")
    out(
        f"Killzone ichida: yutuq {s['killzone']['wins']}, zarar {s['killzone']['losses']} | "
        f"tashqarisida: yutuq {s['outside']['wins']}, zarar {s['outside']['losses']}"
    )
    out(f"CSV: {path}")
    out(
        "Intizom qoidasi: jurnal faylidagi 'Izoh' ustuniga har zarar sababini o'zingiz yozing."
    )
    return 0
