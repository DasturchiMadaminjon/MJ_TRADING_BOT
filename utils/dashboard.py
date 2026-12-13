from flask import (
    Flask,
    abort,
    render_template,
    jsonify,
    request,
    send_from_directory,
    session,
    redirect,
)
import hmac
import logging
import math
import os
import re
import secrets
import threading
import time

from utils import chart_store, webhook_guard, webhook_queue

logger = logging.getLogger(__name__)

# Dashboard HTML: templates/index.html faylida joylashgan.
# Flask avtomatik ravishda templates/ papkasidan qidiradi.

# Loyiha ildiz papkasi (utils/ ning yuqorisidagi papka)
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TEMPLATE_DIR = os.path.join(_BASE_DIR, "templates")
# static/ (grafiklar: static/charts/*.png) faqat login bilan ochiladi: qarang "protected_static".
_STATIC_DIR = os.path.join(_BASE_DIR, "static")

# Kodda tarqalgan eski qiymatlar: ular ommaviy bo'lgani uchun HECH QACHON ishlatilmaydi.
_LEGACY_DEFAULT_PASSWORD = "gemini2024"

# Fayldan (data/bot_state.json) faqat shu ko'rsatish maydonlari sinxronlanadi.
# panic_request / ai_requests kabi boshqaruv maydonlari HECH QACHON ustiga yozilmaydi.
_SYNC_KEYS = (
    "symbols",
    "terminal",
    "signals_log",
    "last_ai_report",
    "risk",
    "shadow_stats",
)

# /api/request_ai: so'rov turi va maxsus (instrument bo'lmagan) nomlar
_AI_TYPE_RE = re.compile(r"^[a-z_]{1,24}$")
_CHART_KEY_RE = re.compile(r"[A-Za-z0-9_-]{1,40}")
_VERDICTS = ("APPROVE", "REJECT", "NO_AI", "PENDING")
_SPECIAL_SYMBOLS = ("SMC", "ALL", "DXY", "NASDAQ", "S&P500")

# smc_summary dan faqat shu maydonlar API ga chiqadi
_SUMMARY_TEXT = ("direction", "session", "fibo_zone", "htf_trend", "ai_verdict", "reason")
_SUMMARY_NUM = ("quality", "entry", "sl", "tp1", "tp2", "tp3", "rr")
_EMPTY_RISK = {"connected": False, "kill_switch": False, "blocked": []}
_EMPTY_SHADOW = {"updated": "", "window_days": 7, "groups": [], "recent": []}


def _finite(value):
    """float yoki None (bool, NaN, inf, matn -> None)."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _public_summary(raw):
    """smc_summary ni oq ro'yxat bo'yicha tozalaydi (dict bo'lmasa None)."""
    if not isinstance(raw, dict):
        return None
    out = {key: chart_store.clean_text(raw.get(key), 2000) for key in _SUMMARY_TEXT}
    for key in _SUMMARY_NUM:
        out[key] = _finite(raw.get(key))
    return out


def _public_symbol(data):
    """bot_state["symbols"][s] dan dashboard uchun xavfsiz ko'rinish."""
    price = _finite(data.get("price"))
    summary = _public_summary(data.get("smc_summary"))
    side = (summary or {}).get("direction", "")
    url = data.get("chart_url")
    verdict = data.get("ai_verdict") or (summary or {}).get("ai_verdict")
    return {
        # 6 ta muhim raqam: EURUSD 1.10234, XAUUSD 2650.55, BTC 97012.5 kesilmaydi
        "price": f"{price:.6g}" if price is not None else "0.000",
        "change": _finite(data.get("change")) or 0,
        "htf_trend": chart_store.clean_text(data.get("htf_trend"), 20),
        "chart_url": url if chart_store.is_chart_url(url) else None,
        "last_analysis_time": chart_store.clean_text(data.get("last_analysis_time"), 32),
        "smc_summary": summary,
        "ai_reason": chart_store.clean_text(data.get("ai_reason")),
        "ai_verdict": verdict if verdict in _VERDICTS else "",
        "signal_state": side if side in ("BUY", "SELL") else "NONE",
        "quality": (summary or {}).get("quality"),
    }

_MAX_BODY_BYTES = 16 * 1024


class _FailureLimiter:
    """IP bo'yicha ketma-ket muvaffaqiyatsiz urinishlarni cheklaydi."""

    def __init__(self, max_failures=5, window_sec=300):
        self.max_failures = max_failures
        self.window_sec = window_sec
        self._hits = {}
        self._lock = threading.Lock()

    def _recent(self, key, now):
        hits = [t for t in self._hits.get(key, []) if now - t < self.window_sec]
        self._hits[key] = hits
        return hits

    def blocked(self, key):
        with self._lock:
            return len(self._recent(key, time.time())) >= self.max_failures

    def record(self, key):
        with self._lock:
            now = time.time()
            self._recent(key, now).append(now)

    def reset(self, key):
        with self._lock:
            self._hits.pop(key, None)


def _dashboard_password(config):
    pwd = (
        os.getenv("DASHBOARD_PASSWORD")
        or (config.get("web") or {}).get("password")
        or ""
    )
    pwd = str(pwd)
    if pwd == _LEGACY_DEFAULT_PASSWORD:
        logger.warning(
            "Dashboard paroli eski ommaviy qiymat: u rad etiladi. "
            "DASHBOARD_PASSWORD muhit o'zgaruvchisini o'rnating."
        )
        return ""
    if not pwd:
        logger.warning(
            "Dashboard paroli sozlanmagan: kirish o'chirilgan. "
            "DASHBOARD_PASSWORD muhit o'zgaruvchisini o'rnating."
        )
    return pwd


def create_app(bot_state: dict, config: dict, lock):
    # Flask ning o'z /static yo'li O'CHIRILGAN (u loginsiz ochiq bo'lardi); o'rniga
    # "protected_static" ishlaydi.
    app = Flask(__name__, template_folder=_TEMPLATE_DIR, static_folder=None)
    app.secret_key = os.getenv("DASHBOARD_SECRET_KEY") or secrets.token_hex(32)
    app.config.update(
        MAX_CONTENT_LENGTH=_MAX_BODY_BYTES,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("DASHBOARD_HTTPS", "") == "1",
    )
    pwd = _dashboard_password(config or {})
    allowed_symbols = list((config or {}).get("symbols") or [])
    login_limiter = _FailureLimiter()
    webhook_limiter = _FailureLimiter()

    @app.route("/favicon.ico")
    def favicon():
        return "", 204

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            ip = request.remote_addr or "?"
            if login_limiter.blocked(ip):
                return "Juda ko'p urinish. Keyinroq qayta urinib ko'ring.", 429
            given = request.form.get("password") or ""
            if pwd and hmac.compare_digest(given.encode("utf-8"), pwd.encode("utf-8")):
                login_limiter.reset(ip)
                session["logged"] = True
                return redirect("/")
            login_limiter.record(ip)
            logger.warning("Dashboard: noto'g'ri parol (IP: %s)", ip)
        return '<html><body style="background:#060912;color:#fff;display:flex;justify-content:center;align-items:center;height:100vh"><form method="POST"><h2 style="color:#00f5ff;margin-bottom:16px">⚡ GEMINI LOGIN</h2><input type="password" name="password" placeholder="Parol" style="padding:12px;border-radius:8px;border:1px solid #333;background:#0b0e1a;color:#fff;display:block;margin-bottom:12px;width:220px"><button type="submit" style="width:100%;padding:12px;background:linear-gradient(135deg,#9e00ff,#00f5ff);border:none;border-radius:8px;color:#fff;font-weight:800;cursor:pointer">KIRISH</button></form></body></html>'  # noqa: E501

    @app.route("/")
    def index():
        if not session.get("logged"):
            return redirect("/login")
        return render_template("index.html")

    @app.route("/static/<path:filename>")
    def protected_static(filename):
        """static/ fayllari (grafik PNG lar) faqat kirgan foydalanuvchiga.

        send_from_directory yo'lni xavfsiz birlashtiradi: ``..`` yoki mutlaq yo'l 404.
        """
        if not session.get("logged"):
            return "", 401
        response = send_from_directory(_STATIC_DIR, filename)
        response.headers["Cache-Control"] = "private, max-age=60"
        return response

    @app.route("/api/chart/<sym_key>")
    def get_chart(sym_key):
        """Simvol grafigi PNG (v27.6 manzili): faqat login bilan.

        Kalit xavfsiz fayl nomiga to'liq mos bo'lishi shart (``sanitize_symbol`` uni
        o'zgartirmaydi): nuqta, ``..``, uzun nom va Windows zaxira nomlari (CON, NUL ...) 400.
        """
        if not session.get("logged"):
            return jsonify({"err": "unauth"}), 401
        if (
            not _CHART_KEY_RE.fullmatch(sym_key or "")
            or chart_store.sanitize_symbol(sym_key) != sym_key
        ):
            abort(400)
        response = send_from_directory(chart_store.charts_dir(), f"{sym_key}.png")
        response.headers["Cache-Control"] = "private, max-age=60"
        return response

    @app.route("/api/symbols_data")
    def sd():
        if not session.get("logged"):
            return jsonify({"err": "unauth"})

        # Alohida jarayonda ishlaganda (PythonAnywhere) holatni fayldan o'qish.
        # Bot bilan bir jarayonda xotiradagi holat eng yangi: fayl uni eskirtirmasin.
        import json

        if (
            os.getenv("PYTHONANYWHERE_DOMAIN")
            or os.getenv("DASHBOARD_SYNC_STATE") == "1"
        ):
            try:
                if os.path.exists("data/bot_state.json"):
                    with open("data/bot_state.json", "r") as f:
                        from_file = json.load(f)
                    with lock:
                        for key in _SYNC_KEYS:
                            if key in from_file:
                                bot_state[key] = from_file[key]
            except Exception as exc:
                logger.warning("bot_state.json sinxronlanmadi: %s", exc)

        symbols_list = bot_state.get("symbols", {})
        terminal = bot_state.get("terminal", {})
        signals = bot_state.get("signals_log", [])
        last_ai = bot_state.get("last_ai_report", "")

        syms_ui = {
            s: _public_symbol(d)
            for s, d in symbols_list.items()
            if isinstance(d, dict)
        }
        risk = bot_state.get("risk")
        shadow = bot_state.get("shadow_stats")

        return jsonify(
            {
                "symbols": syms_ui,
                # JSON obyekt kalitlari saralanishi mumkin: ko'rsatish tartibi alohida ro'yxatda
                "order": list(syms_ui),
                "terminal": terminal,
                "signals": signals,
                "last_ai_report": chart_store.clean_text(last_ai, 6000),
                "risk": risk if isinstance(risk, dict) else dict(_EMPTY_RISK),
                "shadow_stats": (
                    shadow if isinstance(shadow, dict) else dict(_EMPTY_SHADOW)
                ),
            }
        )

    @app.route("/api/request_ai", methods=["POST"])
    def rai():
        if not session.get("logged"):
            return jsonify({"err": "unauth"})
        data = request.get_json(silent=True)
        data = data if isinstance(data, dict) else {}
        req_type = data.get("type", "technical")
        symbol = data.get("symbol", "XAU/USD")
        if not isinstance(req_type, str) or not _AI_TYPE_RE.match(req_type):
            return jsonify({"err": "bad_type"}), 400
        canonical = {
            name.strip().upper(): name.strip()
            for name in list(allowed_symbols) + list(_SPECIAL_SYMBOLS)
            if isinstance(name, str)
        }
        symbol = canonical.get(symbol.strip().upper()) if isinstance(symbol, str) else None
        if symbol is None:
            return jsonify({"err": "bad_symbol"}), 400
        with lock:
            bot_state["ai_requests"].append({"type": req_type, "symbol": symbol})
        return jsonify({"ok": True})

    @app.route("/api/panic", methods=["POST"])
    def panic():
        if not session.get("logged"):
            return jsonify({"err": "unauth"})
        with lock:
            bot_state["panic_request"] = True
        return jsonify({"ok": True})

    @app.route("/webhook", methods=["POST"])
    def webhook():
        """TradingView yoki tashqi manbadan (Pine Script) kelgan signalni qabul qilish.

        Sir (WEBHOOK_SECRET) majburiy: sarlavha X-Webhook-Secret, ?secret= yoki JSON
        ichidagi "secret" maydoni orqali. Sir sozlanmagan bo'lsa webhook o'chirilgan.
        """
        expected = os.getenv("WEBHOOK_SECRET", "").strip()
        if not expected:
            return (
                jsonify({"error": "Webhook o'chirilgan: WEBHOOK_SECRET sozlanmagan"}),
                503,
            )

        ip = request.remote_addr or "?"
        if webhook_limiter.blocked(ip):
            return jsonify({"error": "Juda ko'p urinish"}), 429

        data = request.get_json(silent=True)
        provided = (
            request.headers.get("X-Webhook-Secret")
            or request.args.get("secret")
            or (data.get("secret") if isinstance(data, dict) else None)
        )
        if not webhook_guard.secret_matches(provided, expected):
            webhook_limiter.record(ip)
            logger.warning("Webhook: sir noto'g'ri yoki yo'q (IP: %s)", ip)
            return jsonify({"error": "Ruxsat yo'q"}), 401
        webhook_limiter.reset(ip)

        try:
            clean = webhook_guard.validate_signal(data, allowed_symbols)
        except webhook_guard.WebhookError as exc:
            return jsonify({"error": str(exc)}), 400

        try:
            webhook_queue.push(clean)
        except Exception as exc:
            logger.error("Webhook navbatiga yozilmadi: %s", exc)
            return jsonify({"error": "Navbatga yozib bo'lmadi"}), 500
        return (
            jsonify(
                {
                    "status": "queued",
                    "message": "Signal qabul qilindi va navbatga qo'shildi.",
                }
            ),
            200,
        )

    return app
