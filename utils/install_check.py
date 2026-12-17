"""O'rnatilgan fayllar to'plamini tekshirish ("bot ishlamadi" sababini topish).

Ishga tushirish (loyiha papkasidan):

    python scripts/check_install.py

Tekshiradi: (1) yetishmayotgan fayllar, (2) fayl bor, lekin eski versiya,
(3) `import bot` xatosi, (4) Python paketlari, (5) .env kalit NOMLARI
(qiymatlari hech qachon chop etilmaydi), (6) watchdog.py.
XATO bo'lsa chiqish kodi 1, faqat ogohlantirish bo'lsa 0.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Optional

ERROR = "XATO"
WARNING = "OGOHLANTIRISH"
BASE = "loyihangizning asosiy fayli"

_SF = "titan_signal_fix.zip"
_A = "titan_wave_a.zip"
_B = "titan_wave_b.zip"
_C = "titan_wave_c.zip"

# Fayl -> uning ENG OXIRGI versiyasi qaysi zip da ekani (qo'yish tartibi: SF, A, B, C).
REQUIRED_FILES: dict[str, str] = {
    "bot.py": _C,
    "core/genetic_optimizer.py": _A,
    "core/indicator.py": _C,
    "core/manager.py": BASE,
    "core/watcher.py": _C,
    "utils/ai_engine.py": _A,
    "utils/analytics.py": BASE,
    "utils/chart_generator.py": BASE,
    "utils/dashboard.py": _A,
    "utils/database.py": _A,
    "utils/exchange.py": _A,
    "utils/lot_sizing.py": BASE,
    "utils/mt5_client.py": _C,
    "utils/mt5_stats.py": BASE,
    "utils/news.py": _A,
    "utils/ocr_fallback.py": _B,
    "utils/optimizer_guard.py": _A,
    "utils/outcome.py": _C,
    "utils/persistence.py": _A,
    "utils/position_sizer.py": _SF,
    "utils/price_fetcher.py": BASE,
    "utils/rag_engine.py": _B,
    "utils/risk_guard.py": _C,
    "utils/risk_settings.py": _C,
    "utils/robot_manager.py": _A,
    "utils/signal_gate.py": _A,
    "utils/spread_guard.py": _SF,
    "utils/telegram.py": _SF,
    "utils/telegram_text.py": _SF,
    "utils/tg_channel_reader.py": _A,
    "utils/timeframes.py": _C,
    "utils/web_search.py": BASE,
    "utils/webhook_guard.py": _A,
    "utils/webhook_queue.py": _A,
    "scripts/risk_guard_settings.py": _C,
}

# Yangi versiyada bor, avvalgi versiyalarda YO'Q bo'lgan belgi: fayl bor, lekin
# eski bo'lsa (zip qisman ko'chirilgan) shu orqali aniqlanadi.
VERSION_MARKERS: dict[str, str] = {
    "bot.py": "from utils.outcome import",
    "core/indicator.py": "last_ph is not None",
    "core/watcher.py": "resolve_htf",
    "core/genetic_optimizer.py": "WIN (TP1)",
    "utils/ai_engine.py": "parse_verdict",
    "utils/dashboard.py": "secret_matches",
    "utils/database.py": "_result_class",
    "utils/exchange.py": "cache_ttl_sec",
    "utils/mt5_client.py": "risk_guard",
    "utils/news.py": "blocking_events",
    "utils/persistence.py": "os.replace",
    "utils/position_sizer.py": "below_min",
    "utils/rag_engine.py": "ocr_fallback",
    "utils/robot_manager.py": "ROBOT_ENV_PASSTHROUGH",
    "utils/telegram.py": "split_html",
    "utils/tg_channel_reader.py": "chmod",
}

# import nomi -> (pip nomi, majburiymi)
PACKAGES: dict[str, tuple[str, bool]] = {
    "yaml": ("PyYAML", True),
    "pandas": ("pandas", True),
    "numpy": ("numpy", True),
    "aiohttp": ("aiohttp", True),
    "yfinance": ("yfinance", True),
    "flask": ("Flask", True),
    "matplotlib": ("matplotlib", True),
    "dotenv": ("python-dotenv", True),
    "MetaTrader5": ("MetaTrader5", False),  # faqat Windows + MT5 terminali
}

REQUIRED_ENV = ("TELEGRAM_BOT_TOKEN",)
_AI_KEYS = ("GEMINI_API_KEYS", "GEMINI_API_KEY")

_TOKEN_RE = re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}")


@dataclass(frozen=True)
class Problem:
    """Bitta topilma: daraja, nima bo'lgani va qanday tuzatish."""

    level: str
    text: str
    fix: str


def redact(text: str) -> str:
    """Telegram bot tokeniga o'xshash qismlarni yashiradi."""
    return _TOKEN_RE.sub("<TOKEN-YASHIRILDI>", text)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def find_missing_files(root: Path) -> list[Problem]:
    root = Path(root)
    problems = []
    for rel, label in REQUIRED_FILES.items():
        if not (root / rel).is_file():
            where = label if label.endswith(".zip") else "o'z loyihangizdan"
            problems.append(
                Problem(
                    ERROR,
                    f"Fayl yo'q: {rel}",
                    f"{where} dan {rel} ni shu yo'l bilan nusxalang",
                )
            )
    return problems


def find_stale_files(root: Path) -> list[Problem]:
    root = Path(root)
    problems = []
    for rel, marker in VERSION_MARKERS.items():
        path = root / rel
        if path.is_file() and marker not in _read(path):
            label = REQUIRED_FILES.get(rel, BASE)
            problems.append(
                Problem(
                    ERROR,
                    f"Eski versiya: {rel} (yangi belgi '{marker}' topilmadi)",
                    f"{label} ichidan {rel} ni qayta nusxalang (ustidan yozing)",
                )
            )
    return problems


def find_import_problem(
    root: Path, module: str = "bot", timeout: int = 120
) -> Optional[Problem]:
    """`import <module>` ni alohida jarayonda sinaydi; xato qatorini beradi."""
    root = Path(root)
    code = f"import sys; sys.path.insert(0, {str(root)!r}); import {module}"
    env = dict(os.environ)
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", MPLBACKEND="Agg")
    try:
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return Problem(
            ERROR,
            f"import {module}: {timeout} soniyada tugamadi (vaqt oshdi)",
            "Antivirus/diskni tekshiring; python bot.py ni qo'lda ishga tushiring",
        )
    if proc.returncode == 0:
        return None
    lines = [ln for ln in proc.stderr.strip().splitlines() if ln.strip()]
    last = redact(lines[-1]) if lines else "noma'lum xato"
    return Problem(
        ERROR,
        f"import {module} xatosi: {last}",
        "Shu xato ko'rsatgan faylni (yoki paketni) o'rnating, so'ng qayta tekshiring",
    )


def find_missing_packages(
    finder: Callable[[str], object] = importlib.util.find_spec,
) -> list[Problem]:
    problems = []
    for name, (pip_name, required) in PACKAGES.items():
        if finder(name) is not None:
            continue
        level = ERROR if required else WARNING
        why = "" if required else " (faqat Windows + MT5 terminali uchun)"
        problems.append(
            Problem(
                level,
                f"Paket o'rnatilmagan: {name}{why}",
                f"pip install {pip_name}",
            )
        )
    return problems


def _dotenv_names(path: Path) -> set[str]:
    """`.env` dagi kalit NOMLARI (qiymatlar o'qilmaydi/saqlanmaydi)."""
    names = set()
    if not path.is_file():
        return names
    for raw in _read(path).splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if value.strip().strip("'\"").strip():
            names.add(key.strip().removeprefix("export "))
    return names


def find_env_problems(
    root: Path, environ: Optional[Mapping[str, str]] = None
) -> list[Problem]:
    environ = os.environ if environ is None else environ
    present = _dotenv_names(Path(root) / ".env") | {k for k, v in environ.items() if v}
    problems = []
    for name in REQUIRED_ENV:
        if name not in present:
            problems.append(
                Problem(
                    WARNING,
                    f"{name} topilmadi (.env yoki muhit o'zgaruvchisi)",
                    f".env fayliga {name}=... qo'shing (qiymatni bu yerga yozmang)",
                )
            )
    if not any(name in present for name in _AI_KEYS):
        problems.append(
            Problem(
                WARNING,
                "GEMINI_API_KEYS topilmadi: AI tahlil ishlamaydi",
                ".env fayliga GEMINI_API_KEYS=kalit1,kalit2 qo'shing",
            )
        )
    return problems


def find_launcher_problems(root: Path) -> list[Problem]:
    if (Path(root) / "watchdog.py").is_file():
        return []
    return [
        Problem(
            WARNING,
            "watchdog.py topilmadi (bot_start.bat va bot.bat bg/watchdog uchun kerak)",
            "watchdog.py ni loyiha ildiziga qo'ying yoki `bot.bat` ni yuriting",
        )
    ]


def run_checks(
    root: Path, skip_imports: bool = False, skip_packages: bool = False
) -> list[Problem]:
    problems = find_missing_files(root) + find_stale_files(root)
    if not skip_packages:
        problems += find_missing_packages()
    # Fayl yetishmasa import baribir yiqiladi: takroriy xato bermaymiz
    if not skip_imports and not find_missing_files(root):
        found = find_import_problem(root)
        if found is not None:
            problems.append(found)
    problems += find_env_problems(root) + find_launcher_problems(root)
    return problems


def render_report(problems: list[Problem]) -> str:
    if not problems:
        return "Muammo topilmadi: o'rnatish to'liq ko'rinadi.\n"
    ordered = sorted(problems, key=lambda p: 0 if p.level == ERROR else 1)
    lines = []
    for number, p in enumerate(ordered, 1):
        lines.append(f"{number}. [{p.level}] {p.text}")
        lines.append(f"   Tuzatish: {p.fix}")
    errors = sum(1 for p in problems if p.level == ERROR)
    lines.append("")
    lines.append(f"Jami: {errors} ta xato, {len(problems) - errors} ta ogohlantirish.")
    return "\n".join(lines) + "\n"


def main(argv: list[str], root: Optional[Path] = None) -> int:
    root = Path(root) if root is not None else Path(__file__).resolve().parents[1]
    problems = run_checks(
        root,
        skip_imports="--skip-imports" in argv,
        skip_packages="--skip-packages" in argv,
    )
    print(render_report(problems), end="")
    return 1 if any(p.level == ERROR for p in problems) else 0
