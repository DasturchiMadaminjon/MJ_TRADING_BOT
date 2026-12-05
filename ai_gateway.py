import asyncio
import html
import json
import logging
import os
import re
import shutil
import signal as _signal
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field, field_validator


# --- .ENV FAYLINI ANIQ MANZIL BO'YICHA YUKLASH ---
def resolve_base_dir() -> Path:
    """.env va log fayli turadigan papka.

    Oddiy ishga tushirishda: ai_gateway.py turgan papka. PyInstaller .exe da: .exe turgan papka
    (u yerda __file__ vaqtinchalik papkani ko'rsatadi, .env topilmay qolardi).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = resolve_base_dir()
ENV_PATH = BASE_DIR / ".env"
load_dotenv(dotenv_path=ENV_PATH, override=True)

NO_WINDOW_FLAG = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

_ENV_KEY_RE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def find_env_duplicates(path: Path) -> Dict[str, int]:
    """.env da bir necha marta yozilgan kalit nomlari (nom -> soni). QIYMATLAR hech qachon qaytarilmaydi.

    python-dotenv takroriy kalitda OXIRGI qiymatni oladi, shuning uchun tepadagi to'g'ri qator jimgina
    pastdagi eskirgan qator bilan almashib ketishi mumkin.
    """
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError:
        return {}
    counts: Dict[str, int] = {}
    for line in text.splitlines():
        match = _ENV_KEY_RE.match(line)          # izoh (#...) qatorlari regexga mos kelmaydi
        if match:
            counts[match.group(1)] = counts.get(match.group(1), 0) + 1
    return {name: n for name, n in counts.items() if n > 1}

# --- LOGGING SOZLAMALARI ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
# Token va API kalitlar URL orqali terminalga chiqmasligi uchun httpx logini cheklash
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

logger = logging.getLogger("GeminiAIGateway")


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(float(os.getenv(name, str(default))))
    except ValueError:
        return default


# --- KONFIGURATSIYA (.env dan o'qiladi) ---
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip().strip('"').strip("'")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip().strip('"').strip("'")

MAX_ALLOWED_RISK = _env_float("MAX_ALLOWED_RISK", 1.5)
PRIORITY_LIST = [
    p.strip().lower()
    for p in os.getenv("PROVIDER_PRIORITY", "groq,claude_cli,gemini,openrouter,claude").split(",")
    if p.strip()
]

# Barcha provayderlar uchun umumiy vaqt byudjeti (soniya).
# MUHIM: robotning AI kutish vaqtidan (InpAiTimeoutMs) kamida 1 soniya KAM bo'lsin.
BUDGET_SEC = _env_float("AI_TOTAL_BUDGET_SEC", 5.0)
PROVIDER_TIMEOUT = _env_float("AI_PROVIDER_TIMEOUT_SEC", 4.0)
MIN_PROVIDER_WINDOW = 0.8  # byudjetda shundan kam vaqt qolsa, keyingi provayder chaqirilmaydi

# APPROVE faqat shu ishonchdan yuqori bo'lsa o'tadi
MIN_APPROVE_CONFIDENCE = _env_int("MIN_APPROVE_CONFIDENCE", 55)
# Spred ATR ning shu foizidan oshsa, AI chaqirilmasdan rad etiladi
MAX_SPREAD_ATR_PCT = _env_float("MAX_SPREAD_ATR_PCT", 30.0)
# AI kalitlari umuman bo'lmasa: REJECT (xavfsiz) yoki APPROVE
NO_AI_DECISION = os.getenv("NO_AI_FALLBACK", "REJECT").strip().upper()
NO_AI_RISK = _env_float("NO_AI_FALLBACK_RISK", 0.5)


# AI ko'rsatmasidagi "mantiqiy SL masofasi" (ATR ulushida). Oltin/metall/kripto uchun kengroq:
# MultiPairPro oltin profili SL = 3.5 ATR ishlatadi, V22 robotlari esa Fibonachchi tebranish SL idan foydalanadi.
SL_ATR_MIN = _env_float("SL_ATR_MIN", 0.8)
SL_ATR_MAX = _env_float("SL_ATR_MAX", 3.0)
SL_ATR_MAX_VOLATILE = _env_float("SL_ATR_MAX_VOLATILE", 4.5)
VOLATILE_KINDS = ("GOLD", "METAL", "CRYPTO")


def sl_atr_range(kind: str) -> tuple:
    """(min, max) SL/ATR. Volatil instrumentlar uchun yuqori chegara kengroq (hech qachon forexdan tor emas)."""
    hi = SL_ATR_MAX_VOLATILE if kind in VOLATILE_KINDS else SL_ATR_MAX
    return SL_ATR_MIN, max(hi, SL_ATR_MAX)


# --- KALITSIZ CLAUDE CODE CLI (OAUTH) NI TOPISH ---
def find_claude_cli_path() -> str:
    """Kompyuterdan kalitsiz Claude Code CLI (OAuth) faylini avtomatik topadi."""
    custom = os.getenv("CLAUDE_CLI_PATH", "").strip().strip('"').strip("'")
    if custom and Path(custom).exists():
        return custom

    for name in ("claude.cmd", "claude.exe", "claude"):
        found = shutil.which(name)
        if found:
            return found

    home = Path(os.path.expanduser("~"))
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
    local_appdata = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
    candidates = [
        appdata / "npm" / "claude.cmd",
        appdata / "npm" / "claude",
        home / ".claude" / "local" / "claude.exe",
        home / ".local" / "bin" / "claude.exe",
        local_appdata / "Programs" / "claude" / "claude.exe",
    ]
    for path in candidates:
        if path.exists():
            return str(path)
    return ""


# --- AI MODEL NOMLARI ---
# Standart nomlar provayderlarning hujjatlaridagi joriy modellar (2026-12). .env dagi *_MODEL ularni almashtiradi.
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
DEFAULT_OPENROUTER_MODEL = "openrouter/free"
DEFAULT_CLAUDE_MODEL = "claude-haiku-5-5"
DEFAULT_CLAUDE_CLI_MODEL = "oauth-default"
MODEL_DEFAULTS = {
    "groq": ("GROQ_MODEL", DEFAULT_GROQ_MODEL),
    "gemini": ("GEMINI_MODEL", DEFAULT_GEMINI_MODEL),
    "openrouter": ("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL),
    "claude": ("CLAUDE_MODEL", DEFAULT_CLAUDE_MODEL),
    "claude_cli": ("CLAUDE_CLI_MODEL", DEFAULT_CLAUDE_CLI_MODEL),
}
# Provayder o'chirgan yoki o'chirishni e'lon qilgan nomlar: so'rov xato qaytaradi (404 / not found)
RETIRED_MODELS = {
    "claude-sonnet-4-20250514": "2026-06-15 da o'chirilgan",
    "gemini-2.5-flash": "o'chirish sanasi 2026-10-16 deb e'lon qilingan",
    "gemini-2.0-flash": "2026-06-01 da o'chirilgan",
}


def model_for(provider: str) -> str:
    env_name, default = MODEL_DEFAULTS[provider]
    return os.getenv(env_name, default).strip() or default


def model_warnings() -> List[str]:
    """Faol provayderlar ichida eskirgan model nomi bo'lsa ogohlantirish matnlari."""
    out: List[str] = []
    for provider in get_active_providers():
        model = model_for(provider)
        if model in RETIRED_MODELS:
            env_name = MODEL_DEFAULTS[provider][0]
            out.append(f"{provider}: '{model}' {RETIRED_MODELS[model]}. .env da {env_name} ni yangilang.")
    return out


# --- MAXFIY MA'LUMOTNI YASHIRISH ---
def _secrets() -> List[str]:
    values = (GROQ_API_KEY, OPENROUTER_API_KEY, GEMINI_API_KEY, ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN)
    return [s for s in values if len(s) >= 8]


def redact(text: Any) -> str:
    """Xato matnidan API kalit va tokenlarni olib tashlaydi (log va Telegram uchun)."""
    out = str(text)
    for secret in _secrets():
        out = out.replace(secret, "***")
    out = re.sub(r"(key=)[^&\s'\"]+", r"\1***", out)
    out = re.sub(r"/bot[0-9]+:[A-Za-z0-9_-]+", "/bot***", out)
    return out


# --- INSTRUMENT TURI ---
CURRENCIES = {
    "USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "SGD", "HKD", "NOK", "SEK",
    "DKK", "PLN", "CZK", "HUF", "MXN", "ZAR", "TRY", "CNH", "CNY",
}
CRYPTO_PREFIXES = ("BTC", "ETH", "SOL", "XRP", "LTC", "DOGE", "ADA", "BNB", "DOT", "AVAX")


def classify_symbol(symbol: str) -> str:
    """FOREX, FOREX_JPY, GOLD, METAL, CRYPTO yoki OTHER."""
    s = re.sub(r"[^A-Z]", "", symbol.upper())
    if s.startswith(("XAU", "GOLD")):
        return "GOLD"
    if s.startswith(("XAG", "XPT", "XPD", "SILVER")):
        return "METAL"
    if s.startswith(CRYPTO_PREFIXES):
        return "CRYPTO"
    if len(s) >= 6 and s[:3] in CURRENCIES and s[3:6] in CURRENCIES:
        return "FOREX_JPY" if "JPY" in s[:6] else "FOREX"
    return "OTHER"


def guess_point(kind: str) -> float:
    """Robot 'point' yubormasa, instrument turiga qarab taxminiy punkt hajmi (zaxira)."""
    return {
        "FOREX": 0.00001,
        "FOREX_JPY": 0.001,
        "GOLD": 0.01,
        "METAL": 0.001,
        "CRYPTO": 0.01,
    }.get(kind, 0.0)


KIND_TITLES = {
    "FOREX": "Forex juftligi",
    "FOREX_JPY": "Forex juftligi (JPY)",
    "GOLD": "Oltin (XAUUSD)",
    "METAL": "Qimmatbaho metall",
    "CRYPTO": "Kriptovalyuta CFD",
    "OTHER": "Boshqa instrument",
}

PROFILE_HINTS = {
    "FOREX": "1 pip = 10 punkt. Spred odatda 10-30 punkt (1-3 pip). Sessiya: London va Nyu-York.",
    "FOREX_JPY": "1 pip = 10 punkt (0.01 narx). Spred odatda 10-30 punkt. Sessiya: Tokio, London, Nyu-York.",
    "GOLD": "1 punkt = $0.01. Spred odatda 20-60 punkt ($0.2-0.6) normal. Yangilik paytida volatillik keskin oshadi.",
    "METAL": "Volatillik yuqori, spred oltindan keng bo'lishi mumkin.",
    "CRYPTO": "24/7 savdo, volatillik yuqori, spred keng bo'lishi mumkin, dam olish kunlari likvidlik past.",
    "OTHER": "Instrument turi noma'lum: spredni faqat ATR ga nisbatan baholang.",
}


def build_system_prompt(kind: str) -> str:
    top = MAX_ALLOWED_RISK
    sl_lo, sl_hi = sl_atr_range(kind)
    mid_lo, mid_hi = round(top * 0.4, 2), round(top * 0.7, 2)
    strong_lo = round(top * 0.8, 2)
    return (
        "Sen professional risk-menejer va treydersan (SMC, trend va pullback strategiyalari).\n"
        "Vazifang: MetaTrader 5 robotidan kelgan signalni baholash va kapitalni himoya qilish.\n\n"
        f"INSTRUMENT: {KIND_TITLES.get(kind, KIND_TITLES['OTHER'])}. {PROFILE_HINTS.get(kind, PROFILE_HINTS['OTHER'])}\n\n"
        "BAHOLASH MEZONLARI:\n"
        "1. Trend: EMA50 va EMA200 yo'nalishga mos bo'lishi kerak (BUY: EMA50 > EMA200, SELL: EMA50 < EMA200).\n"
        "2. Spred: faqat 'Spred/ATR' foiziga qarab baholanadi, punkt soniga emas. "
        "15% gacha yaxshi, 15-25% qabul qilinadi, 25% dan yuqori yomon.\n"
        f"3. SL masofasi: ATR ning {sl_lo:.1f}-{sl_hi:.1f} oralig'ida mantiqiy. Juda tor yoki juda keng SL yomon.\n"
        "4. R:R (TP3 ga): kamida 1.5 bo'lishi kerak.\n"
        "5. RSI: BUY uchun 68 dan yuqori yoki SELL uchun 32 dan past (ekstremal zona) bo'lsa ehtiyot bo'l.\n"
        "6. Oxirgi shamlar: keskin spayk yoki qarama-qarshi kuchli sham bo'lsa ehtiyot bo'l.\n\n"
        "QAROR:\n"
        "- Signal sifatli bo'lsa 'APPROVE', aks holda 'REJECT'.\n"
        f"- APPROVE da risk_percent 0.3 dan {top} gacha: o'rtacha signal {mid_lo}-{mid_hi}%, "
        f"kuchli A+ konfluensiya {strong_lo}-{top}%.\n"
        "- confidence: signal sifatiga ishonching, 0 dan 100 gacha butun son.\n"
        "- Faqat va faqat quyidagi JSON formatida javob qaytar (hech qanday qo'shimcha matnsiz):\n"
        '{"decision": "APPROVE" yoki "REJECT", "risk_percent": 1.0, "confidence": 85, '
        '"reason": "Qisqa o\'zbekcha izoh"}'
    )


# --- MODELLAR ---
class TradeSignalRequest(BaseModel):
    symbol: str = Field(..., json_schema_extra={"example": "EURUSD"})
    timeframe: str = Field(..., json_schema_extra={"example": "H1"})
    direction: str = Field(..., json_schema_extra={"example": "SELL"})
    entry_price: float
    sl_price: float
    tp1_price: float
    tp3_price: float
    ema_fast: float
    ema_slow: float
    rsi: float
    atr: float
    spread_points: int
    balance: float
    equity: float
    open_positions: int = 0
    recent_candles: List[Dict[str, float]] = Field(default_factory=list)
    # Ixtiyoriy: yangi robotlar yuboradi. Bo'lmasa instrument turiga qarab taxmin qilinadi.
    point: float = 0.0
    spread_atr_pct: float = 0.0

    @field_validator("direction")
    @classmethod
    def _direction_ok(cls, v: str) -> str:
        v = v.strip().upper()
        if v not in ("BUY", "SELL"):
            raise ValueError("direction BUY yoki SELL bo'lishi shart")
        return v

    @field_validator("symbol", "timeframe")
    @classmethod
    def _short_text(cls, v: str) -> str:
        v = v.strip()
        if not v or len(v) > 24:
            raise ValueError("matn bo'sh yoki juda uzun")
        return v


class TradeDecisionResponse(BaseModel):
    decision: str
    risk_percent: float
    confidence: int
    provider_used: str
    reason: str


class TradeEventRequest(BaseModel):
    """MT5 dan keladigan bitim ochilishi va qisman/to'liq yopilish hodisalari."""

    symbol: str = Field(..., json_schema_extra={"example": "EURUSD"})
    timeframe: str = Field(default="H1", json_schema_extra={"example": "H1"})
    event_type: str = Field(
        ...,
        json_schema_extra={"example": "TP1_PARTIAL"},
    )  # OPENED, TP1_PARTIAL, TP2_PARTIAL, BREAK_EVEN, TP3_CLOSED, SL_HIT, CLOSED
    direction: str = Field(..., json_schema_extra={"example": "SELL"})
    ticket: int = Field(default=0)
    entry_price: float = Field(default=0.0)
    event_price: float = Field(default=0.0)
    new_sl: float = Field(default=0.0)
    closed_lots: float = Field(default=0.0)
    remaining_lots: float = Field(default=0.0)
    profit_usd: float = Field(default=0.0)
    balance: float = Field(default=0.0)
    equity: float = Field(default=0.0)
    note: str = Field(default="")


# --- YORDAMCHI FUNKSIYALAR ---
_NUM_RE = re.compile(r"-?\d+(?:[.,]\d+)?")


def _to_float(value: Any, default: float) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    match = _NUM_RE.search(str(value))
    if not match:
        return default
    try:
        return float(match.group(0).replace(",", "."))
    except ValueError:
        return default


def _to_int(value: Any, default: int) -> int:
    return int(round(_to_float(value, float(default))))


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    """AI javobidan toza JSON obyektni ajratib oladi."""
    cleaned = raw_text.strip()
    if "```" in cleaned:
        parts = cleaned.split("```")
        for part in parts:
            part = part.strip()
            if part.startswith("json"):
                part = part[4:].strip()
            if part.startswith("{") and part.endswith("}"):
                cleaned = part
                break
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


def append_jsonl_log(entry: Dict[str, Any]) -> None:
    """Hodisani trade_ai_logs.jsonl fayliga yozadi. Log xatosi savdo qarorini buzmaydi."""
    try:
        log_path = BASE_DIR / "trade_ai_logs.jsonl"
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as exc:
        logger.error(f"Log yozilmadi: {exc}")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_metrics(signal: TradeSignalRequest) -> Dict[str, Any]:
    """AI ga arifmetika qildirmaymiz: SL/ATR, R:R va spred/ATR ni o'zimiz hisoblaymiz."""
    kind = classify_symbol(signal.symbol)
    point = signal.point if signal.point > 0 else guess_point(kind)
    sl_dist = abs(signal.entry_price - signal.sl_price)
    reward = abs(signal.tp3_price - signal.entry_price)

    spread_atr: Optional[float] = None
    if signal.spread_atr_pct > 0:
        spread_atr = signal.spread_atr_pct
    elif point > 0 and signal.atr > 0:
        spread_atr = signal.spread_points * point / signal.atr * 100.0

    return {
        "kind": kind,
        "point": point,
        "sl_atr": (sl_dist / signal.atr) if signal.atr > 0 else None,
        "rr_tp3": (reward / sl_dist) if sl_dist > 0 else None,
        "spread_atr_pct": spread_atr,
    }


def rule_guard(signal: TradeSignalRequest, metrics: Dict[str, Any]) -> Optional[str]:
    """Aniq qoidalar: buzilsa AI chaqirilmaydi (tez va arzon). Sabab matnini qaytaradi."""
    buy = signal.direction == "BUY"
    if buy and not (signal.sl_price < signal.entry_price < signal.tp3_price):
        return "SL/TP geometriyasi noto'g'ri (BUY)"
    if not buy and not (signal.tp3_price < signal.entry_price < signal.sl_price):
        return "SL/TP geometriyasi noto'g'ri (SELL)"
    if signal.atr <= 0:
        return "ATR noto'g'ri (<= 0)"
    spread_atr = metrics.get("spread_atr_pct")
    if spread_atr is not None and spread_atr > MAX_SPREAD_ATR_PCT:
        return f"Spred ATR ning {spread_atr:.0f}% ini tashkil qiladi (limit {MAX_SPREAD_ATR_PCT:.0f}%)"
    return None


def build_user_prompt(signal: TradeSignalRequest, metrics: Dict[str, Any]) -> str:
    def fmt(v: Optional[float], digits: int = 2) -> str:
        return "noma'lum" if v is None else f"{v:.{digits}f}"

    return (
        f"Savdo juftligi: {signal.symbol} ({signal.timeframe})\n"
        f"Yo'nalish: {signal.direction}\n"
        f"Kirish narxi: {signal.entry_price} | SL: {signal.sl_price} | TP1: {signal.tp1_price} | TP3: {signal.tp3_price}\n"
        f"EMA50: {signal.ema_fast} | EMA200: {signal.ema_slow}\n"
        f"RSI(14): {signal.rsi} | ATR(14): {signal.atr}\n"
        f"Spred: {signal.spread_points} punkt | Spred/ATR: {fmt(metrics['spread_atr_pct'], 1)}%\n"
        f"SL masofasi: {fmt(metrics['sl_atr'])} ATR | R:R (TP3 ga): {fmt(metrics['rr_tp3'])}\n"
        f"Ochiq pozitsiyalar: {signal.open_positions}\n"
        f"Hisob Balansi: {signal.balance} USD | Equity: {signal.equity} USD\n"
        f"Oxirgi shamlar (OHLC): {json.dumps(signal.recent_candles[-5:])}"
    )


def build_decision(parsed: Dict[str, Any], provider: str) -> TradeDecisionResponse:
    decision = str(parsed.get("decision", "REJECT")).strip().upper()
    if decision not in ("APPROVE", "REJECT"):
        decision = "REJECT"

    risk = _to_float(parsed.get("risk_percent"), 0.5)
    safe_risk = max(0.1, min(MAX_ALLOWED_RISK, risk))
    confidence = max(0, min(100, _to_int(parsed.get("confidence"), 70)))
    reason = str(parsed.get("reason") or "AI tahlili yakunlandi.").strip()[:300]

    if decision == "APPROVE" and confidence < MIN_APPROVE_CONFIDENCE:
        decision = "REJECT"
        reason = f"Past ishonch ({confidence}% < {MIN_APPROVE_CONFIDENCE}%). {reason}"

    return TradeDecisionResponse(
        decision=decision,
        risk_percent=round(safe_risk, 2),
        confidence=confidence,
        provider_used=provider,
        reason=reason,
    )


def get_active_providers() -> List[str]:
    """Faol API kalitiga yoki kalitsiz Claude CLI (OAuth) ga ega provayderlar ro'yxati."""
    key_map = {
        "groq": GROQ_API_KEY,
        "claude_cli": find_claude_cli_path(),
        "openrouter": OPENROUTER_API_KEY,
        "gemini": GEMINI_API_KEY,
        "claude": ANTHROPIC_API_KEY,
    }
    return [p for p in PRIORITY_LIST if key_map.get(p)]


# Xato bergan provayderni qisqa muddat chetlab o'tish (429 da uzoqroq)
_provider_cooldown: Dict[str, float] = {}


def _mark_failure(provider: str, exc: Optional[BaseException]) -> None:
    seconds = 15.0
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
        seconds = 60.0
    elif exc is not None and ("429" in str(exc) or "rate limit" in str(exc).lower()):
        seconds = 60.0
    _provider_cooldown[provider] = time.monotonic() + seconds


def _available(providers: List[str]) -> List[str]:
    now = time.monotonic()
    ready = [p for p in providers if _provider_cooldown.get(p, 0.0) <= now]
    return ready or providers


# --- AI PROVAYDERLAR ---
def _cli_model_args() -> List[str]:
    """CLAUDE_CLI_MODEL standart ('oauth-default') bo'lsa --model berilmaydi: CLI o'z obunasidagi modelni tanlaydi."""
    cli_model = model_for("claude_cli")
    return ["--model", cli_model] if cli_model and cli_model != DEFAULT_CLAUDE_CLI_MODEL else []


def _cli_command(claude_bin: str, extra_args: List[str]) -> "tuple[str, List[str]]":
    """Ishga tushiriladigan (dastur, argumentlar). Windows .cmd/.bat o'rami cmd.exe orqali chaqiriladi."""
    if claude_bin.lower().endswith((".cmd", ".bat")):
        return "cmd.exe", ["/c", claude_bin, "-p", *extra_args]
    return claude_bin, ["-p", *extra_args]


def _kill_command(pid: int) -> List[str]:
    """Windows: jarayon DARAXTINI (cmd.exe + node) majburan to'xtatadi. proc.kill() faqat cmd.exe ni o'ldiradi."""
    return ["taskkill", "/PID", str(pid), "/T", "/F"]


async def _terminate_process(proc: "asyncio.subprocess.Process") -> None:
    """CLI jarayonini va uning bolalarini to'xtatadi. Hech qachon xato ko'tarmaydi (tozalash qaytarilmasligi kerak)."""
    if proc.returncode is not None:
        return
    try:
        if os.name == "nt":
            killer = await asyncio.create_subprocess_exec(
                *_kill_command(proc.pid),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                creationflags=NO_WINDOW_FLAG,
            )
            await asyncio.wait_for(killer.wait(), timeout=3.0)
        else:
            os.killpg(proc.pid, _signal.SIGKILL)  # jarayon start_new_session bilan ochilgan: guruh = jarayon + bolalar
    except Exception:  # noqa: BLE001 - jarayon allaqachon tugagan yoki taskkill topilmadi
        pass
    try:
        proc.kill()
    except Exception:  # noqa: BLE001
        pass
    try:
        await asyncio.wait_for(proc.wait(), timeout=3.0)
    except Exception:  # noqa: BLE001
        pass


async def call_claude_cli(system_prompt: str, user_prompt: str, timeout: float) -> str:
    """Kalitsiz Claude Code CLI (OAuth sessiya) orqali asinxron tahlil.

    Vaqt tugasa YOKI tashqi byudjet vazifani bekor qilsa (CancelledError) jarayon daraxti to'xtatiladi.
    """
    claude_bin = find_claude_cli_path()
    if not claude_bin:
        raise RuntimeError("Claude Code CLI topilmadi")

    full_prompt = (
        f"{system_prompt}\n\n"
        "=== MT5 SAVDO SIGNALI MA'LUMOTLARI ===\n"
        f"{user_prompt}"
    )

    clean_env = os.environ.copy()
    # Muhim: ANTHROPIC_API_KEY olib tashlanadi, shunda Claude CLI lokal OAuth obunasidan foydalanadi
    clean_env.pop("ANTHROPIC_API_KEY", None)
    clean_env["PYTHONIOENCODING"] = "utf-8"

    exe, args = _cli_command(claude_bin, _cli_model_args())
    popen_kwargs: Dict[str, Any] = {"creationflags": NO_WINDOW_FLAG} if os.name == "nt" else {"start_new_session": True}

    proc = await asyncio.create_subprocess_exec(
        exe,
        *args,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=clean_env,
        **popen_kwargs,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(input=full_prompt.encode("utf-8")),
            timeout=timeout,
        )
    except BaseException:  # TimeoutError, CancelledError (tashqi byudjet) va boshqalar: jarayon yetim qolmasin
        await _terminate_process(proc)
        raise

    out = stdout_bytes.decode("utf-8", errors="replace").strip()
    if proc.returncode == 0 and out:
        return out
    err = stderr_bytes.decode("utf-8", errors="replace").strip() or out or f"Exit code {proc.returncode}"
    raise RuntimeError(redact(err[:220]))


async def call_groq(system_prompt: str, user_prompt: str, timeout: float) -> str:
    """Groq LPU API orqali tezkor tahlil."""
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model_for("groq"),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


async def call_openrouter(system_prompt: str, user_prompt: str, timeout: float) -> str:
    """OpenRouter API orqali zaxira va bepul modellar tahlili."""
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://tadbikor.uz",
        "X-Title": "Gemini SMC Titan MT5",
    }
    payload = {
        "model": model_for("openrouter"),
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.1,
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


async def call_gemini(system_prompt: str, user_prompt: str, timeout: float) -> str:
    """Google Gemini API. Kalit URL da emas, sarlavhada yuboriladi (xato matniga tushmaydi)."""
    model = model_for("gemini")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {
        "x-goog-api-key": GEMINI_API_KEY,
        "Content-Type": "application/json",
    }
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": user_prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]


async def call_claude(system_prompt: str, user_prompt: str, timeout: float) -> str:
    """Anthropic Claude API orqali tahlil."""
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": ANTHROPIC_API_KEY,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    payload = {
        "model": model_for("claude"),
        "max_tokens": 300,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
        "temperature": 0.1,
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.json()["content"][0]["text"]


PROVIDER_CALLERS: Dict[str, Callable[[str, str, float], Awaitable[str]]] = {
    "groq": call_groq,
    "claude_cli": call_claude_cli,
    "openrouter": call_openrouter,
    "gemini": call_gemini,
    "claude": call_claude,
}


# --- TELEGRAM ---
async def send_telegram_message(text: str) -> bool:
    """Telegram'ga HTML xavfsiz formatda xabar yuboradi (429 da bir marta qayta urinadi)."""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.warning("Telegram o'chiq: .env da TELEGRAM_BOT_TOKEN yoki TELEGRAM_CHAT_ID topilmadi.")
        return False

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    body = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    for attempt in (1, 2):
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json=body)
            if resp.status_code == 200:
                logger.info(f"Telegram xabari muvaffaqiyatli yuborildi (ChatID: {TELEGRAM_CHAT_ID})")
                return True
            if resp.status_code == 429 and attempt == 1:
                try:
                    wait = float(resp.json().get("parameters", {}).get("retry_after", 2))
                except (ValueError, TypeError, AttributeError):
                    wait = 2.0
                await asyncio.sleep(min(wait, 5.0))
                continue
            logger.error(f"Telegram API xatosi ({resp.status_code}): {redact(resp.text)}")
            return False
        except Exception as exc:  # noqa: BLE001
            logger.error(f"Telegram ulanish xatosi: {redact(repr(exc))}")
            return False
    return False


def format_evaluation_message(signal: TradeSignalRequest, result: TradeDecisionResponse) -> str:
    status_icon = "✅" if result.decision == "APPROVE" else "⛔"
    return (
        f"🤖 <b>Gemini SMC AI ({html.escape(result.provider_used.upper())})</b>\n"
        f"📊 <b>{html.escape(signal.symbol)} {html.escape(signal.timeframe)}</b> — <b>{html.escape(signal.direction)}</b>\n"
        f"🎯 Kirish: <code>{signal.entry_price}</code> | SL: <code>{signal.sl_price}</code> | TP3: <code>{signal.tp3_price}</code>\n"
        f"{status_icon} Qaror: <b>{result.decision}</b> (Ishonch: {result.confidence}%)\n"
        f"🛡 Risk: <b>{result.risk_percent}%</b> | Balans: <code>{signal.balance}$</code>\n"
        f"💬 Izoh: {html.escape(result.reason)}"
    )


CLOSED_EVENTS = {"TP3_CLOSED", "SL_HIT", "CLOSED"}

EVENT_TITLES = {
    "OPENED": "🚀 <b>YANGI BITIM OCHILDI</b>",
    "TP1_PARTIAL": "🎯 <b>TP1 URILDI — 50% QISMAN YOPILDI</b>",
    "TP2_PARTIAL": "🎯🎯 <b>TP2 URILDI — 25% YOPILDI + BREAK-EVEN</b>",
    "BREAK_EVEN": "🛡️ <b>STOP LOSS ZARARSIZLIKKA (BE) KO‘CHDI</b>",
    "TP3_CLOSED": "🏆 <b>TP3 — BITIM TO‘LIQ FOYDA BILAN YOPILDI</b>",
    "SL_HIT": "🛑 <b>STOP LOSS URILDI</b>",
    "CLOSED": "📌 <b>BITIM YOPILDI</b>",
}


def format_trade_event(event: TradeEventRequest) -> str:
    ev_code = event.event_type.strip().upper()
    header = EVENT_TITLES.get(ev_code, f"📢 <b>BITIM HOLATI ({html.escape(ev_code)})</b>")
    closed = ev_code in CLOSED_EVENTS
    pnl_sign = "+" if event.profit_usd > 0 else ""

    lines = [
        header,
        f"📊 <b>{html.escape(event.symbol)} {html.escape(event.timeframe)}</b> — <b>{html.escape(event.direction)}</b>"
        + (f" (<code>#{event.ticket}</code>)" if event.ticket else ""),
    ]
    if event.entry_price > 0 or event.event_price > 0:
        price_label = "Yopilish narxi" if closed else "Joriy narx"
        lines.append(f"📍 Kirish: <code>{event.entry_price}</code> | {price_label}: <code>{event.event_price}</code>")
    if event.new_sl > 0 and not closed:
        lines.append(f"🔒 Yangi SL: <code>{event.new_sl}</code>")

    if ev_code == "OPENED":
        if event.remaining_lots > 0:
            lines.append(f"📦 Hajm: <b>{event.remaining_lots:.2f} lot</b>")
    elif closed:
        if event.closed_lots > 0:
            lines.append(f"📦 Yopildi: <b>{event.closed_lots:.2f} lot</b>")
    elif event.closed_lots > 0 or event.remaining_lots > 0:
        lines.append(f"📦 Yopildi: <b>{event.closed_lots:.2f} lot</b> | Qoldi: <b>{event.remaining_lots:.2f} lot</b>")

    if event.profit_usd != 0.0 or ev_code != "OPENED":
        lines.append(f"💵 Natija: <b>{pnl_sign}{event.profit_usd:.2f} USD</b>")
    if event.balance > 0:
        lines.append(f"💰 Balans: <code>{event.balance:.2f}$</code> | Equity: <code>{event.equity:.2f}$</code>")
    if event.note.strip():
        lines.append(f"💬 Izoh: {html.escape(event.note.strip())}")
    return "\n".join(lines)


# --- ILOVA ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Server ishga tushganda .env bog'lanishini va Claude CLI mavjudligini tekshiradi."""
    active = get_active_providers()
    cli_path = find_claude_cli_path()
    logger.info(f".env fayl manzili: {ENV_PATH} (Mavjud: {ENV_PATH.exists()})")
    logger.info(f"Claude CLI (OAuth): {'ULANGAN -> ' + cli_path if cli_path else 'TOPILMADI'}")
    logger.info(f"Faol AI provayderlar: {active}")
    logger.info(
        f"Telegram holati: {'ULANGAN' if (TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID) else 'ULANMAGAN'} "
        f"(Token uzunligi: {len(TELEGRAM_BOT_TOKEN)}, ChatID: {TELEGRAM_CHAT_ID})"
    )
    logger.info(
        f"Vaqt byudjeti: {BUDGET_SEC}s | Min ishonch: {MIN_APPROVE_CONFIDENCE}% | "
        f"Maks spred/ATR: {MAX_SPREAD_ATR_PCT}% | AI yo'q bo'lsa: {NO_AI_DECISION}"
    )
    active_models = {p: model_for(p) for p in active}
    logger.info(f"AI modellari: {active_models}")
    for warning in model_warnings():
        logger.warning(f"ESKIRGAN MODEL: {warning}")
    for name, count in find_env_duplicates(ENV_PATH).items():
        logger.warning(f".env da {name} {count} marta yozilgan: OXIRGI qator ishlaydi. Ortiqchasini o'chiring.")
    if BUDGET_SEC >= 5.5:
        logger.warning("AI_TOTAL_BUDGET_SEC robotning AI kutish vaqtidan kichik bo'lishi shart (kamida 1s zaxira).")
    yield


app = FastAPI(
    title="Gemini SMC Titan AI Risk Gateway",
    version="2.5.1",
    lifespan=lifespan,
)


def _finish(
    signal: TradeSignalRequest,
    metrics: Dict[str, Any],
    result: TradeDecisionResponse,
    background_tasks: BackgroundTasks,
    started: float,
) -> TradeDecisionResponse:
    """Natijani logga yozadi va Telegram'ni FONDA yuboradi (robot javobni kutib qolmaydi)."""
    elapsed = time.monotonic() - started
    append_jsonl_log(
        {
            "type": "signal_evaluation",
            "time": _now_iso(),
            "elapsed_sec": round(elapsed, 2),
            "signal": signal.model_dump(),
            "metrics": metrics,
            "ai": result.model_dump(),
        }
    )
    logger.info(
        f"QAROR [{result.provider_used.upper()}] {signal.symbol}: {result.decision} | "
        f"Risk: {result.risk_percent}% | {elapsed:.2f}s | Sabab: {result.reason}"
    )
    background_tasks.add_task(send_telegram_message, format_evaluation_message(signal, result))
    return result


@app.get("/", include_in_schema=False)
def root_redirect() -> RedirectResponse:
    """Asosiy manzil (http://127.0.0.1:8000/) ochilganda avtomatik /docs sahifasiga yo'naltiradi."""
    return RedirectResponse(url="/docs")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    """Brauzer avtomatik ikonka so'raganda 404 log chiqarmaslik uchun bo'sh 204 javob qaytaradi."""
    return Response(status_code=204)


@app.get("/health")
async def health_check() -> Dict[str, Any]:
    """Server, AI provayderlar, Claude CLI va Telegram holatini tekshirish."""
    chat = TELEGRAM_CHAT_ID
    cli_path = find_claude_cli_path()
    return {
        "status": "online",
        "version": app.version,
        "env_loaded": ENV_PATH.exists(),
        "claude_cli_available": bool(cli_path),
        "claude_cli_path": cli_path or None,
        "active_ai_providers": get_active_providers(),
        "models": {p: model_for(p) for p in get_active_providers()},
        "model_warnings": model_warnings(),
        "env_duplicates": find_env_duplicates(ENV_PATH),
        "telegram_enabled": bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID),
        "telegram_chat_id": ("***" + chat[-4:]) if chat else None,
        "budget_sec": BUDGET_SEC,
        "timestamp": _now_iso(),
    }


@app.post("/test-telegram")
async def telegram_check_endpoint() -> Dict[str, Any]:
    """Telegram integratsiyasini tezkor tekshirish nuqtasi."""
    sent = await send_telegram_message(
        f"✅ <b>Gemini SMC AI Gateway v{app.version}</b>\n"
        f"🔗 <code>{html.escape(str(ENV_PATH))}</code> muvaffaqiyatli ulandi!"
    )
    return {"ok": sent}


@app.post("/evaluate", response_model=TradeDecisionResponse)
async def evaluate_signal(signal: TradeSignalRequest, background_tasks: BackgroundTasks) -> TradeDecisionResponse:
    """MT5 dan kelgan savdo signalini baholaydi. Telegram xabari fonda yuboriladi."""
    started = time.monotonic()
    metrics = compute_metrics(signal)

    # 1) Aniq qoidalar: buzilsa AI chaqirilmaydi
    violation = rule_guard(signal, metrics)
    if violation:
        return _finish(
            signal,
            metrics,
            TradeDecisionResponse(
                decision="REJECT", risk_percent=0.0, confidence=100, provider_used="rules", reason=violation
            ),
            background_tasks,
            started,
        )

    # 2) AI kalitlari va Claude CLI umuman yo'q
    active = get_active_providers()
    if not active:
        logger.warning(f"Hech qanday AI kaliti yoki Claude CLI topilmadi! Qaror: {NO_AI_DECISION}")
        approve = NO_AI_DECISION == "APPROVE"
        return _finish(
            signal,
            metrics,
            TradeDecisionResponse(
                decision="APPROVE" if approve else "REJECT",
                risk_percent=NO_AI_RISK if approve else 0.0,
                confidence=50,
                provider_used="none_fallback",
                reason="AI kalitlari kiritilmagan." + (f" {NO_AI_RISK}% risk bilan ruxsat." if approve else " Xavfsizlik uchun rad etildi."),
            ),
            background_tasks,
            started,
        )

    # 3) AI zanjiri umumiy vaqt byudjeti ichida
    system_prompt = build_system_prompt(metrics["kind"])
    user_prompt = build_user_prompt(signal, metrics)
    deadline = started + BUDGET_SEC
    last_error = "AI javob bermadi"

    for provider in _available(active):
        remaining = deadline - time.monotonic()
        if remaining < MIN_PROVIDER_WINDOW:
            last_error = f"{last_error} | vaqt byudjeti tugadi"
            break
        try:
            logger.info(f"[{signal.symbol}] AI tahlil so'ralmoqda -> {provider.upper()} (qolgan {remaining:.1f}s)...")
            raw_reply = await asyncio.wait_for(
                PROVIDER_CALLERS[provider](system_prompt, user_prompt, min(remaining, PROVIDER_TIMEOUT)),
                timeout=remaining,
            )
            result = build_decision(extract_json_object(raw_reply), provider)
            return _finish(signal, metrics, result, background_tasks, started)
        except asyncio.TimeoutError:
            last_error = f"{provider}: vaqt tugadi"
            _mark_failure(provider, None)
            logger.error(f"{provider.upper()} vaqtida javob bermadi")
        except Exception as exc:  # noqa: BLE001
            last_error = redact(f"{provider}: {exc}")
            _mark_failure(provider, exc)
            logger.error(f"{provider.upper()} ishlamadi, keyingi provayderga o'tilmoqda -> {last_error}")

    err_msg = f"Barcha AI provayderlarda xato: {last_error[:120]}"
    return _finish(
        signal,
        metrics,
        TradeDecisionResponse(
            decision="REJECT", risk_percent=0.0, confidence=0, provider_used="error_fallback", reason=redact(err_msg)
        ),
        background_tasks,
        started,
    )


@app.post("/trade-event")
async def notify_trade_event(event: TradeEventRequest, background_tasks: BackgroundTasks) -> Dict[str, Any]:
    """TP1 (50%), TP2 (25% + BE), TP3 va SL hodisalarini Telegramga fonda yuboradi."""
    ev_code = event.event_type.strip().upper()
    pnl_sign = "+" if event.profit_usd > 0 else ""

    append_jsonl_log({"type": "trade_event", "time": _now_iso(), "event": event.model_dump()})
    logger.info(
        f"TRADE EVENT [{ev_code}] {event.symbol} {event.direction} | "
        f"P&L: {pnl_sign}{event.profit_usd:.2f}$ | Balans: {event.balance:.2f}$"
    )
    background_tasks.add_task(send_telegram_message, format_trade_event(event))
    return {"ok": True, "queued": True, "event_type": ev_code}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))