"""Monitoring oynasi uchun grafik (PNG) saqlash va SMC tahlil xulosasi.

bot.py AI uchun grafikni chizganda (``draw_chart_bytes``) PNG shu yerda
``static/charts/<simvol>.png`` ga saqlanadi va ``bot_state["symbols"][simvol]`` ga
``chart_url``, ``last_analysis_time``, ``smc_summary``, ``ai_reason`` yoziladi.

Xavfsizlik
    * Simvol nomi fayl nomiga aylanishdan oldin tozalanadi (``sanitize_symbol``):
      faqat ``A-Z a-z 0-9 _ -``; ``..``, ``/``, ``\\``, NUL va Windows zaxira nomlari
      (CON, NUL, COM1 ...) o'tmaydi, uzunlik <= 40.
    * Faqat haqiqiy PNG (imzo bo'yicha) va <= 8 MB qabul qilinadi; yozish atomik
      (vaqtinchalik fayl + os.replace).
    * ``static/`` papkasi dashboardda faqat login bilan ochiladi (utils/dashboard.py).
    * Matnlar (AI sababi va h.k.) ``clean_text`` dan o'tadi: boshqaruv belgilari olib
      tashlanadi, uzunlik cheklanadi. HTML ESCAPE QILINMAYDI: ko'rsatish tomonida faqat
      ``textContent`` ishlatiladi (templates/index.html).
"""

import logging
import math
import os
import re
import tempfile
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL_PREFIX = "/static/charts/"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_PNG_BYTES = 8 * 1024 * 1024
NAME_LIMIT = 40
TEXT_LIMIT = 2000

_RESERVED = (
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
# Ikki manzil: /static/charts/<nom>.png?v=<vaqt> (D2) va /api/chart/<nom>?t=<vaqt> (v27.6).
_URL_RE = re.compile(
    r"^(?:/static/charts/[A-Za-z0-9_-]{1,40}\.png(?:\?v=\d{1,12})?"
    r"|/api/chart/[A-Za-z0-9_-]{1,40}(?:\?[tv]=\d{1,12})?)$"
)
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def charts_dir() -> str:
    """Grafiklar papkasi: <loyiha ildizi>/static/charts (cwd ga bog'liq emas)."""
    return os.path.join(_BASE_DIR, "static", "charts")


def sanitize_symbol(symbol: Any) -> str:
    """Simvolni fayl nomi uchun xavfsiz shaklga keltiradi ('EUR/USD' -> 'EUR_USD')."""
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", str(symbol if symbol is not None else ""))
    name = re.sub(r"_+", "_", name).strip("_-")[:NAME_LIMIT].strip("_-")
    if not name:
        return "symbol"
    if name.upper() in _RESERVED:
        return f"sym_{name}"
    return name


def chart_filename(symbol: Any) -> str:
    return f"{sanitize_symbol(symbol)}.png"


def is_chart_url(url: Any) -> bool:
    """Faqat bizning grafik manzilimiz (img.src ga xavfsiz qo'yish uchun)."""
    return isinstance(url, str) and bool(_URL_RE.match(url))


def save_chart(
    png_bytes: Any, symbol: Any, base_dir: Optional[str] = None
) -> Optional[str]:
    """PNG ni saqlab, ``/static/charts/<nom>.png?v=<vaqt>`` manzilini qaytaradi.

    Yaroqsiz ma'lumot (PNG emas, bo'sh, katta) yoki yozish xatosida None (istisno yo'q).
    """
    if not isinstance(png_bytes, (bytes, bytearray)):
        return None
    data = bytes(png_bytes)
    if len(data) <= len(PNG_MAGIC) or not data.startswith(PNG_MAGIC):
        return None
    if len(data) > MAX_PNG_BYTES:
        logger.warning("[CHART] PNG juda katta (%d bayt): saqlanmadi", len(data))
        return None
    folder = base_dir or charts_dir()
    name = chart_filename(symbol)
    final = os.path.join(folder, name)
    tmp_path = None
    try:
        os.makedirs(folder, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(prefix=".chart_", suffix=".tmp", dir=folder)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_path, final)
        tmp_path = None
        return f"{URL_PREFIX}{name}?v={int(os.path.getmtime(final))}"
    except OSError as exc:
        logger.warning("[CHART] %s saqlanmadi: %s", name, type(exc).__name__)
        return None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def clean_text(value: Any, limit: int = TEXT_LIMIT) -> str:
    """Matnni xavfsiz uzunlikka keltiradi va boshqaruv belgilarini olib tashlaydi."""
    if value is None:
        return ""
    return _CTRL_RE.sub("", str(value))[:limit]


def _num(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, 6) if math.isfinite(number) else None


def fibo_zone(df: Any, lookback: int = 100) -> str:
    """Narx joylashgan Fibo zonasi (indikatordagi qoida bilan bir xil).

    Oxirgi ``lookback`` sham diapazoni; qaytish chuqurligi >= 0.618: discount,
    <= 0.382: premium, o'rtasi: equilibrium, diapazon yo'q: neutral.
    """
    try:
        tail = df.tail(lookback)
        high = float(tail["high"].max())
        low = float(tail["low"].min())
        price = float(df["close"].iloc[-1])
    except Exception:
        return "neutral"
    rng = high - low
    if not all(math.isfinite(v) for v in (high, low, price)) or rng <= 0:
        return "neutral"
    retracement = (high - price) / rng
    if retracement >= 0.618:
        return "discount"
    if retracement <= 0.382:
        return "premium"
    return "equilibrium"


def build_smc_summary(
    *,
    direction: Any,
    entry: Any,
    sl: Any,
    tp1: Any,
    tp2: Any = None,
    tp3: Any = None,
    quality: Any = None,
    reason: Any = "",
    session: Any = "",
    fibo_zone: Any = "",
    htf_trend: Any = "",
    ai_verdict: Any = "",
) -> Dict[str, Any]:
    """Dashboard uchun SMC xulosasi (JSON-xavfsiz: NaN/inf yo'q, matnlar cheklangan)."""
    side = str(direction or "").strip().upper()
    e, s_l, t1 = _num(entry), _num(sl), _num(tp1)
    rr = None
    if None not in (e, s_l, t1) and e != s_l:
        rr = round(abs(t1 - e) / abs(e - s_l), 6)
    return {
        "direction": side if side in ("BUY", "SELL") else "",
        "session": clean_text(session, 80),
        "fibo_zone": clean_text(fibo_zone, 20),
        "htf_trend": clean_text(htf_trend, 20),
        "quality": _num(quality),
        "entry": e,
        "sl": s_l,
        "tp1": t1,
        "tp2": _num(tp2),
        "tp3": _num(tp3),
        "rr": rr,
        "ai_verdict": clean_text(ai_verdict, 12),
        "reason": clean_text(reason),
    }
