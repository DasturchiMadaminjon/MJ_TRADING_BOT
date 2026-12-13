"""Soya (shadow) rejimi jurnali va R-birlik statistikasi.

Maqsad: AI filtri haqiqatan foyda keltiryaptimi? Buning uchun skaner chiqargan HAR BIR
signal (AI APPROVE ham, AI REJECT ham) jurnalga yoziladi va keyin virtual ravishda
kuzatiladi: sham high/low SL yoki TP1 ga tegsa natija R birlikda saqlanadi.
Haftalik hisobot APPROVE / REJECT / BARCHA guruhlarini solishtiradi (Expectancy,
Profit Factor, Max Drawdown R, ketma-ket zararlar).

Qoidalar
    * R = (chiqish - kirish) / |kirish - SL|, SELL uchun ishora teskari.
      SL = -1.0R, TP1 = +RR. Bir shamda ham SL, ham TP1 bo'lsa: LOSS (konservativ).
    * Status: OPEN | WIN | LOSS | BE | EXPIRED. BE: |R| < 0.05 (qo'lda/tashqi yopilish).
      EXPIRED (72 soatda hal bo'lmagan) statistikaga KIRMAYDI, OPEN ham.
    * ai_verdict: APPROVE | REJECT | NO_AI (AI tekshiruvi o'chiq bo'lganda). NO_AI faqat
      BARCHA guruhiga kiradi.
    * slippage_pips: musbat = yomon (BUY kutilganidan qimmat, SELL arzon); manfiy = foydali.
      Pip: forex 0.0001 (JPY 0.01), metall 0.1, boshqalar 1.0 (narx birligi).
    * Statistika: p = yutuq ulushi, q = zarar ulushi (BE alohida, nol R deb olinadi),
      W = o'rtacha yutuq R, L = o'rtacha zarar |R|;  Expectancy = p*W - q*L
      (BE bo'lmasa aynan p*W - (1-p)*L). Profit Factor = jami yutuq R / jami zarar R.

Xavfsizlik: barcha SQL parametrlangan (`?`), matn maydonlari faqat qiymat sifatida
saqlanadi; CSV matn kataklari formula belgisi bilan boshlanmaydi.
"""

import csv
import hashlib
import logging
import math
import os
import re
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence

from utils import outcome
from utils.shadow_jsonl import (  # noqa: F401  (v27.6 JSONL jurnali: eski nomlar)
    DEFAULT_JOURNAL_PATH,
    _normalize_verdict,
    _rewrite_entries,
    compute_r_multiple,
    export_weekly_csv,
    load_entries,
    record_signal,
    summarize_group,
    summarize_journal,
    update_entry_outcome,
)
from utils.spread_guard import classify_symbol

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = os.path.join("data", "shadow_journal.db")

VERDICTS = ("APPROVE", "REJECT", "NO_AI")
OPEN, WIN, LOSS, BE, EXPIRED = "OPEN", "WIN", "LOSS", "BE", "EXPIRED"
CLOSED_STATUSES = (WIN, LOSS, BE)

BE_BAND_R = 0.05  # |R| shundan kichik bo'lsa: zararsizlik (BE)
EXPIRE_AFTER_HOURS = 72.0  # shundan keyin hal bo'lmagan signal EXPIRED
FILL_MAX_AGE_HOURS = 6.0  # MT5 bitimi shu muddatgacha bo'lgan signalga bog'lanadi
_TEXT_LIMIT = 64

_COLUMNS = (
    "id",
    "sig_hash",
    "timestamp_utc",
    "symbol",
    "direction",
    "timeframe",
    "entry",
    "sl",
    "tp1",
    "tp2",
    "ai_verdict",
    "quality_score",
    "session",
    "expected_entry",
    "actual_fill",
    "slippage_pips",
    "status",
    "result_r",
    "exit_price",
    "closed_at",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS shadow_signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sig_hash TEXT NOT NULL UNIQUE,
    timestamp_utc TEXT NOT NULL,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL,
    timeframe TEXT,
    entry REAL NOT NULL,
    sl REAL NOT NULL,
    tp1 REAL NOT NULL,
    tp2 REAL,
    ai_verdict TEXT NOT NULL,
    quality_score REAL,
    session TEXT,
    expected_entry REAL,
    actual_fill REAL,
    slippage_pips REAL,
    status TEXT NOT NULL DEFAULT 'OPEN',
    result_r REAL,
    exit_price REAL,
    closed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_shadow_status ON shadow_signals(status);
CREATE INDEX IF NOT EXISTS idx_shadow_ts ON shadow_signals(timestamp_utc);
"""

REPORT_COLUMNS = (
    "group",
    "period_from",
    "period_to",
    "trades",
    "wins",
    "losses",
    "be",
    "open",
    "win_rate_pct",
    "avg_r",
    "avg_win_r",
    "avg_loss_r",
    "expectancy_r",
    "profit_factor",
    "max_drawdown_r",
    "max_consecutive_losses",
    "total_r",
)


# ── sof yordamchilar ──────────────────────────────────────────────────────────
def _utc(moment: Optional[datetime] = None) -> datetime:
    """Vaqtni UTC ga keltiradi (naive = UTC; None = hozir)."""
    if moment is None:
        return datetime.now(timezone.utc)
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _fmt(moment: datetime) -> str:
    return _utc(moment).strftime("%Y-%m-%d %H:%M:%S")


def _parse(text: Optional[str]) -> Optional[datetime]:
    if not text:
        return None
    try:
        return _utc(datetime.strptime(str(text)[:19], "%Y-%m-%d %H:%M:%S"))
    except ValueError:
        return None


def _finite(value: Any) -> Optional[float]:
    """float yoki None (NaN, inf, matn -> None)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _direction(value: Any) -> Optional[str]:
    side = str(value or "").strip().upper()
    return side if side in ("BUY", "SELL") else None


def symbol_key(symbol: Any) -> str:
    """'EUR/USD', 'EURUSDm', 'EURUSD.a' -> harf-raqamli katta shakl (moslash uchun)."""
    return re.sub(r"[^A-Za-z0-9]", "", str(symbol or "")).upper()


def _symbols_match(a: str, b: str) -> bool:
    ka, kb = symbol_key(a), symbol_key(b)
    return bool(ka and kb) and (ka == kb or ka.startswith(kb) or kb.startswith(ka))


def pip_size(symbol: Any) -> float:
    """1 pip narxda qancha: forex 0.0001 (JPY 0.01), metall 0.1, boshqalar 1.0."""
    kind = classify_symbol(str(symbol or ""))
    if kind == "forex":
        return 0.01 if symbol_key(symbol)[3:6] == "JPY" else 0.0001
    if kind == "metal":
        return 0.1
    return 1.0


def compute_r(direction: str, entry: float, sl: float, exit_price: float) -> float:
    """R-birlik natija: (chiqish - kirish) / |kirish - SL|; SELL uchun ishora teskari.

    Xavf masofasi nol bo'lsa ValueError. SL da chiqish aynan -1.0 beradi.
    """
    risk = abs(float(entry) - float(sl))
    if not math.isfinite(risk) or risk == 0.0:
        raise ValueError("Kirish va SL bir xil: R hisoblab bo'lmaydi.")
    sign = 1.0 if _direction(direction) == "BUY" else -1.0
    return round(sign * (float(exit_price) - float(entry)) / risk, 6) + 0.0


def compute_stats(rows: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Yopilgan (WIN/LOSS/BE) qatorlar bo'yicha statistika. OPEN/EXPIRED hisobga kirmaydi.

    Qaytadi: trades, wins, losses, be, win_rate (%), avg_r, avg_win_r, avg_loss_r,
    expectancy, profit_factor (None = zarar yo'q), profit_factor_text, max_drawdown_r,
    max_consecutive_losses, total_r, gross_win_r, gross_loss_r. Hammasi JSON-xavfsiz.
    """
    trades = []
    for row in rows:
        r = _finite(row.get("result_r"))
        if row.get("status") in CLOSED_STATUSES and r is not None:
            trades.append(
                (
                    str(row.get("closed_at") or ""),
                    int(row.get("id") or 0),
                    row["status"],
                    r,
                )
            )
    trades.sort(key=lambda t: (t[0], t[1]))

    n = len(trades)
    wins = [t[3] for t in trades if t[2] == WIN]
    losses = [abs(t[3]) for t in trades if t[2] == LOSS]
    be_count = sum(1 for t in trades if t[2] == BE)
    gross_win = math.fsum(wins)
    gross_loss = math.fsum(losses)
    avg_win = gross_win / len(wins) if wins else 0.0
    avg_loss = gross_loss / len(losses) if losses else 0.0
    p = len(wins) / n if n else 0.0
    q = len(losses) / n if n else 0.0

    equity = peak = max_dd = 0.0
    streak = max_streak = 0
    for _ts, _id, status, r in trades:
        equity += r
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
        streak = streak + 1 if status == LOSS else 0
        max_streak = max(max_streak, streak)

    if gross_loss > 0:
        pf: Optional[float] = gross_win / gross_loss
        pf_text = f"{pf:.2f}"
    else:
        pf = None
        pf_text = "∞" if gross_win > 0 else "—"

    total_r = math.fsum(t[3] for t in trades)
    return {
        "trades": n,
        "wins": len(wins),
        "losses": len(losses),
        "be": be_count,
        "win_rate": p * 100.0,
        "avg_r": total_r / n if n else 0.0,
        "avg_win_r": avg_win,
        "avg_loss_r": avg_loss,
        "expectancy": p * avg_win - q * avg_loss,
        "profit_factor": pf,
        "profit_factor_text": pf_text,
        "max_drawdown_r": max_dd,
        "max_consecutive_losses": max_streak,
        "total_r": total_r,
        "gross_win_r": gross_win,
        "gross_loss_r": gross_loss,
    }


# ── jurnal ────────────────────────────────────────────────────────────────────
class ShadowJournal:
    """SQLite asosidagi soya jurnali (har amal alohida ulanish; thread-xavfsiz)."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path
        self._lock = threading.RLock()
        folder = os.path.dirname(os.path.abspath(db_path))
        os.makedirs(folder, exist_ok=True)
        # closing(): `with conn` faqat commit qiladi, yopmaydi. Python 3.11+ da yopilmagan
        # ulanish GC gacha ochiq turadi va Windows'da faylni o'chirishga yo'l qo'ymaydi.
        with closing(self._connect()) as conn, conn:
            conn.executescript(_SCHEMA)

    # -- ichki ---------------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _query(self, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        with self._lock, closing(self._connect()) as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def _execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Yozuvni bajaradi va o'zgargan qatorlar sonini qaytaradi."""
        with self._lock, closing(self._connect()) as conn:
            with conn:
                return conn.execute(sql, params).rowcount

    # -- yozish --------------------------------------------------------------
    def record_signal(
        self,
        *,
        symbol: str,
        direction: str,
        timeframe: str = "",
        entry: float,
        sl: float,
        tp1: float,
        tp2: Optional[float] = None,
        ai_verdict: str = "APPROVE",
        quality_score: Optional[float] = None,
        session: str = "",
        expected_entry: Optional[float] = None,
        now: Optional[datetime] = None,
    ) -> int:
        """Signalni jurnalga yozadi va id qaytaradi. Noto'g'ri ma'lumotda ValueError.

        Bir xil setup (simvol, yo'nalish, narxlar) bir soat ichida ikki marta yozilmaydi:
        mavjud yozuv id si qaytadi.
        """
        side = _direction(direction)
        sym = str(symbol or "").strip()[:_TEXT_LIMIT]
        verdict = str(ai_verdict or "").strip().upper()
        if not sym or not symbol_key(sym):
            raise ValueError("Simvol bo'sh.")
        if side is None:
            raise ValueError(f"Yo'nalish noto'g'ri: {direction!r}")
        if verdict not in VERDICTS:
            raise ValueError(f"AI hukmi noto'g'ri: {ai_verdict!r}")
        raw = {"entry": entry, "sl": sl, "tp1": tp1}
        px = {name: _finite(value) for name, value in raw.items()}
        for name, value in px.items():
            if value is None or value <= 0:
                raise ValueError(f"{name} noto'g'ri: {raw[name]!r}")
        e, s_l, t1 = px["entry"], px["sl"], px["tp1"]
        ok = (s_l < e < t1) if side == "BUY" else (t1 < e < s_l)
        if not ok:
            raise ValueError("SL/Entry/TP1 tartibi yo'nalishga mos emas.")
        t2 = None if tp2 is None else _finite(tp2)
        if tp2 is not None and (t2 is None or t2 <= 0):
            raise ValueError(f"tp2 noto'g'ri: {tp2!r}")
        quality = None if quality_score is None else _finite(quality_score)
        expected = e if expected_entry is None else _finite(expected_entry)
        if expected is None or expected <= 0:
            raise ValueError(f"expected_entry noto'g'ri: {expected_entry!r}")

        moment = _utc(now)
        digest = hashlib.sha256(
            f"{symbol_key(sym)}|{side}|{e:.8g}|{s_l:.8g}|{t1:.8g}|{moment:%Y%m%d%H}".encode()
        ).hexdigest()[:32]
        with self._lock, closing(self._connect()) as conn:
            with conn:
                cur = conn.execute(
                    "INSERT OR IGNORE INTO shadow_signals (sig_hash, timestamp_utc, symbol, "
                    "direction, timeframe, entry, sl, tp1, tp2, ai_verdict, quality_score, "
                    "session, expected_entry, status) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        digest,
                        _fmt(moment),
                        sym,
                        side,
                        str(timeframe or "")[:16],
                        e,
                        s_l,
                        t1,
                        t2,
                        verdict,
                        quality,
                        str(session or "")[:_TEXT_LIMIT],
                        expected,
                        OPEN,
                    ),
                )
                if cur.rowcount:
                    return int(cur.lastrowid)
            found = conn.execute(
                "SELECT id FROM shadow_signals WHERE sig_hash = ?", (digest,)
            ).fetchone()
            return int(found["id"])

    def record_fill(
        self,
        symbol: str,
        direction: str,
        fill_price: Any,
        now: Optional[datetime] = None,
        max_age_hours: float = FILL_MAX_AGE_HOURS,
    ) -> Optional[Dict[str, Any]]:
        """MT5 haqiqiy kirish narxini eng yangi mos APPROVE/NO_AI signalga bog'laydi.

        Faqat OPEN va hali fill yozilmagan signal; REJECT signalga hech qachon yozilmaydi.
        Slippage (pip) hisoblanadi. Mos signal yo'q yoki narx yaroqsiz bo'lsa None.
        """
        side = _direction(direction)
        fill = _finite(fill_price)
        if side is None or fill is None or fill <= 0:
            return None
        moment = _utc(now)
        with self._lock:
            candidates = self._query(
                "SELECT * FROM shadow_signals WHERE status = ? AND direction = ? "
                "AND actual_fill IS NULL AND ai_verdict IN ('APPROVE','NO_AI') "
                "ORDER BY id DESC",
                (OPEN, side),
            )
            for row in candidates:
                born = _parse(row["timestamp_utc"])
                if born is None or (moment - born) > timedelta(hours=max_age_hours):
                    continue
                if not _symbols_match(symbol, row["symbol"]):
                    continue
                expected = row["expected_entry"] or row["entry"]
                diff = (fill - expected) if side == "BUY" else (expected - fill)
                slip = round(diff / pip_size(row["symbol"]), 4) + 0.0
                changed = self._execute(
                    "UPDATE shadow_signals SET actual_fill = ?, slippage_pips = ? "
                    "WHERE id = ? AND actual_fill IS NULL",
                    (fill, slip, row["id"]),
                )
                return self.get(row["id"]) if changed else None
        return None

    def _finish(
        self,
        sig_id: int,
        status: str,
        exit_price: Optional[float],
        result_r: Optional[float],
        now: Optional[datetime],
    ) -> bool:
        """OPEN signalni yopadi (faqat OPEN: ikki marta yopilmaydi)."""
        changed = self._execute(
            "UPDATE shadow_signals SET status = ?, exit_price = ?, result_r = ?, "
            "closed_at = ? WHERE id = ? AND status = ?",
            (status, exit_price, result_r, _fmt(_utc(now)), sig_id, OPEN),
        )
        return bool(changed)

    def settle(
        self,
        row: Dict[str, Any],
        df: Any,
        now: Optional[datetime] = None,
        max_age_hours: float = EXPIRE_AFTER_HOURS,
    ) -> Optional[str]:
        """Virtual natija: signaldan keyingi shamlar high/low (utils/outcome.py).

        WIN = +RR (TP1), LOSS = -1.0R (SL). Hal bo'lmasa va `max_age_hours` o'tgan bo'lsa
        EXPIRED. Yangi statusni qaytaradi; o'zgarish bo'lmasa None.
        """
        if not row or row.get("status") != OPEN:
            return None
        sig_id = int(row["id"])
        born = _parse(row["timestamp_utc"])
        found = None
        if df is not None and len(df):
            found = outcome.resolve_exit(
                row["direction"], row["sl"], row["tp1"], outcome.bars_since(df, born)
            )
        if found:
            status, exit_price = found
            r = compute_r(row["direction"], row["entry"], row["sl"], exit_price)
            return status if self._finish(sig_id, status, exit_price, r, now) else None
        if born is not None and (_utc(now) - born) >= timedelta(hours=max_age_hours):
            return EXPIRED if self._finish(sig_id, EXPIRED, None, None, now) else None
        return None

    def close_signal(
        self, sig_id: int, exit_price: Any, now: Optional[datetime] = None
    ) -> Optional[str]:
        """Tashqi/qo'lda yopilish (masalan MT5 bitimi BE da yopildi): R hisoblanadi,
        status R ga qarab WIN | LOSS | BE (|R| < 0.05). Yopilmasa None."""
        row = self.get(sig_id)
        px = _finite(exit_price)
        if not row or row["status"] != OPEN or px is None or px <= 0:
            return None
        r = compute_r(row["direction"], row["entry"], row["sl"], px)
        status = WIN if r >= BE_BAND_R else LOSS if r <= -BE_BAND_R else BE
        return status if self._finish(sig_id, status, px, r, now) else None

    # -- o'qish --------------------------------------------------------------
    def get(self, sig_id: int) -> Optional[Dict[str, Any]]:
        rows = self._query("SELECT * FROM shadow_signals WHERE id = ?", (int(sig_id),))
        return rows[0] if rows else None

    def open_signals(self) -> List[Dict[str, Any]]:
        return self._query(
            "SELECT * FROM shadow_signals WHERE status = ? ORDER BY id", (OPEN,)
        )

    def recent(self, limit: int = 20) -> List[Dict[str, Any]]:
        """Eng so'nggi signallar (yangisi birinchi), dashboard tarixi uchun."""
        n = max(1, min(int(limit), 200))
        return self._query(
            "SELECT * FROM shadow_signals ORDER BY id DESC LIMIT ?", (n,)
        )

    def _window(
        self,
        verdict: Optional[str],
        since: Optional[datetime],
        until: Optional[datetime],
    ):
        clauses, params = [], []
        if verdict:
            clauses.append("ai_verdict = ?")
            params.append(verdict)
        if since is not None:
            clauses.append("timestamp_utc >= ?")
            params.append(_fmt(since))
        if until is not None:
            clauses.append("timestamp_utc < ?")
            params.append(_fmt(until))
        return (" AND " + " AND ".join(clauses)) if clauses else "", params

    def report(
        self, since: Optional[datetime] = None, until: Optional[datetime] = None
    ) -> List[Dict[str, Any]]:
        """APPROVE / REJECT / BARCHA guruhlari (signal vaqti [since, until) oralig'ida)."""
        out = []
        for group, verdict in (
            ("APPROVE", "APPROVE"),
            ("REJECT", "REJECT"),
            ("BARCHA", None),
        ):
            extra, params = self._window(verdict, since, until)
            rows = self._query(
                "SELECT * FROM shadow_signals WHERE status IN (?,?,?)" + extra,
                [WIN, LOSS, BE, *params],
            )
            open_n = self._query(
                "SELECT COUNT(*) AS n FROM shadow_signals WHERE status = ?" + extra,
                [OPEN, *params],
            )[0]["n"]
            stats = compute_stats(rows)
            stats.update(
                group=group,
                open=int(open_n),
                period_from=_fmt(since) if since is not None else "",
                period_to=_fmt(until) if until is not None else "",
            )
            out.append(stats)
        return out

    def closed_r_values(
        self, verdict: Optional[str] = None, since: Optional[datetime] = None
    ) -> List[float]:
        """Yopilgan (WIN/LOSS/BE) signallarning R qiymatlari, signal vaqti bo'yicha tartibda.

        ``verdict``: APPROVE | REJECT | None (hammasi). Foyda ehtimoli hisobi uchun
        (``utils/profit_probability.py``).
        """
        extra, params = self._window(verdict, since, None)
        rows = self._query(
            "SELECT result_r FROM shadow_signals WHERE status IN (?,?,?) "
            "AND result_r IS NOT NULL" + extra + " ORDER BY timestamp_utc, id",
            [WIN, LOSS, BE, *params],
        )
        values = [_finite(r["result_r"]) for r in rows]
        return [v for v in values if v is not None]


def dashboard_summary(
    journal: "ShadowJournal",
    now: Optional[datetime] = None,
    days: int = 7,
    recent: int = 20,
) -> Dict[str, Any]:
    """Dashboard kartasi uchun: so'nggi `days` kun guruhlari + oxirgi signallar (JSON-xavfsiz)."""
    moment = _utc(now)
    groups = journal.report(since=moment - timedelta(days=days), until=None)
    rows = [
        {
            "id": r["id"],
            "time": r["timestamp_utc"],
            "symbol": r["symbol"],
            "direction": r["direction"],
            "ai_verdict": r["ai_verdict"],
            "status": r["status"],
            "result_r": r["result_r"],
            "quality": r["quality_score"],
            "session": r["session"] or "",
            "slippage_pips": r["slippage_pips"],
        }
        for r in journal.recent(recent)
    ]
    return {
        "updated": _fmt(moment),
        "window_days": int(days),
        "groups": groups,
        "recent": rows,
    }


# ── hisobot formatlash ───────────────────────────────────────────────────────
def _safe_text(value: Any) -> str:
    """CSV matn katagi formula (= + - @) bilan boshlanmasin."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def report_csv_rows(report: Iterable[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Hisobot guruhlarini CSV qatorlariga aylantiradi (REPORT_COLUMNS tartibida)."""
    rows = []
    for g in report:
        rows.append(
            {
                "group": _safe_text(g["group"]),
                "period_from": _safe_text(g.get("period_from", "")),
                "period_to": _safe_text(g.get("period_to", "")),
                "trades": str(g["trades"]),
                "wins": str(g["wins"]),
                "losses": str(g["losses"]),
                "be": str(g["be"]),
                "open": str(g.get("open", 0)),
                "win_rate_pct": f"{g['win_rate']:.2f}",
                "avg_r": f"{g['avg_r']:.4f}",
                "avg_win_r": f"{g['avg_win_r']:.4f}",
                "avg_loss_r": f"{g['avg_loss_r']:.4f}",
                "expectancy_r": f"{g['expectancy']:.4f}",
                "profit_factor": g["profit_factor_text"],
                "max_drawdown_r": f"{g['max_drawdown_r']:.2f}",
                "max_consecutive_losses": str(g["max_consecutive_losses"]),
                "total_r": f"{g['total_r']:.4f}",
            }
        )
    return rows


def write_report_csv(report: Iterable[Dict[str, Any]], path: str) -> str:
    """Hisobotni CSV ga yozadi (papka yo'q bo'lsa yaratadi). Yozilgan yo'lni qaytaradi."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=REPORT_COLUMNS)
        writer.writeheader()
        writer.writerows(report_csv_rows(report))
    return path


def format_report_text(report: Iterable[Dict[str, Any]]) -> str:
    """Konsol/Telegram uchun qisqa jadval."""
    head = (
        f"{'Guruh':<8}{'Savdo':>6}{'WR%':>8}{'AvgR':>8}{'Exp(R)':>8}"
        f"{'PF':>7}{'MaxDD':>7}{'ZararQ':>7}{'Ochiq':>6}"
    )
    lines = [head, "-" * len(head)]
    for g in report:
        lines.append(
            f"{g['group']:<8}{g['trades']:>6}{g['win_rate']:>8.1f}{g['avg_r']:>8.2f}"
            f"{g['expectancy']:>8.2f}{g['profit_factor_text']:>7}{g['max_drawdown_r']:>7.2f}"
            f"{g['max_consecutive_losses']:>7}{g.get('open', 0):>6}"
        )
    return "\n".join(lines)
