"""GENETIK_KOD.md generatori (utils/genetic_code.py) va hujjatning koddan eskirmasligi.

Birinchi qism: generatorning sof funksiyalari (vaqtinchalik fayllar bilan).
Ikkinchi qism: haqiqiy repo, `GENETIK_KOD.md` dagi AUTO bloklar kod bilan mos.
Mos kelmasa: `python scripts/genetic_index.py --write`.
"""

import sys
import textwrap
from pathlib import Path

import pytest

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from utils import genetic_code as gc  # noqa: E402


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text), encoding="utf-8")
    return path


# --------------------------------------------------------------------------- fayllar


def test_list_python_files_skips_cache_tests_and_stray_copy(tmp_path):
    _write(tmp_path, "bot.py", "x = 1\n")
    _write(tmp_path, "core/a.py", "x = 1\n")
    _write(tmp_path, "core/__pycache__/a.cpython-313.pyc.py", "x = 1\n")
    _write(tmp_path, "tests/test_a.py", "x = 1\n")
    _write(tmp_path, "utils/b.py", "x = 1\n")
    _write(tmp_path, "utils/bot.py", "x = 1\n")  # ko'chirilgan nusxa (root bot.py ning dublikati)
    _write(tmp_path, "scripts/run.py", "x = 1\n")
    assert gc.list_python_files(tmp_path) == [
        "bot.py", "core/a.py", "scripts/run.py", "utils/b.py",
    ]


# --------------------------------------------------------------------------- modul tavsifi


def test_describe_module_lists_public_api_only_with_source_text_signatures():
    src = textwrap.dedent('''
        """Birinchi qator.

        Ikkinchi qator.
        """
        import os

        def pub(a: int, b: "list[int]" = [1, 2], *rest, key=None, **kw) -> bool:
            """Ochiq funksiya.

            Batafsil.
            """
            return True

        def _hidden():
            pass

        async def go(x):
            return x

        class Box(Base):
            """Quti."""
            def put(self, item, qty=1):
                pass
            def _internal(self):
                pass
            @staticmethod
            def make(n: float) -> "Box":
                """Yaratadi."""
                return Box()
    ''')
    info = gc.describe_module("pkg/mod.py", src)
    assert info.path == "pkg/mod.py"
    assert info.summary == "Birinchi qator."
    assert info.items == [
        "def pub(a: int, b: \"list[int]\" = [1, 2], *rest, key=None, **kw) -> bool  # Ochiq funksiya.",
        "async def go(x)",
        "class Box(Base)  # Quti.",
        "    def put(self, item, qty=1)",
        "    @staticmethod def make(n: float) -> \"Box\"  # Yaratadi.",
    ]


def test_describe_module_can_include_private_methods_for_orchestrator_files():
    src = textwrap.dedent('''
        def _module_private(): pass
        class Bot:
            def __init__(self): pass
            def __repr__(self): return "x"
            async def _scan(self, s):
                """Skaner."""
            def run(self): pass
    ''')
    default = gc.describe_module("bot.py", src)
    assert default.items == ["class Bot", "    def __init__(self)", "    def run(self)"]
    full = gc.describe_module("bot.py", src, include_private_methods=True)
    assert full.items == [
        "class Bot",
        "    def __init__(self)",
        "    async def _scan(self, s)  # Skaner.",
        "    def run(self)",
    ]


def test_describe_module_survives_syntax_error():
    info = gc.describe_module("bad.py", "def (:\n")
    assert info.items == []
    assert "o'qib bo'lmadi" in info.summary


def test_summary_is_trimmed_and_single_line():
    src = '"""' + ("juda uzun " * 30) + '"""\n'
    info = gc.describe_module("m.py", src)
    assert "\n" not in info.summary
    assert len(info.summary) <= gc.SUMMARY_LIMIT + 1


# --------------------------------------------------------------------------- baza


def test_extract_tables_reads_create_table_blocks():
    src = '''
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                time TEXT, symbol TEXT,
                result TEXT DEFAULT 'PENDING'
            )
        """)
        DDL = "CREATE TABLE IF NOT EXISTS stats (key TEXT PRIMARY KEY, value TEXT)"
        conn.execute("ALTER TABLE signals ADD COLUMN mt5_ticket INTEGER")
    '''
    tables = gc.extract_tables(textwrap.dedent(src))
    assert tables == [
        ("signals", "id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, symbol TEXT, result TEXT DEFAULT 'PENDING'"),
        ("stats", "key TEXT PRIMARY KEY, value TEXT"),
    ]


def test_extract_alter_columns_are_collected_per_table():
    src = textwrap.dedent('''
        cursor.execute(f"ALTER TABLE signals ADD COLUMN {col} {typ}")
        conn.execute("ALTER TABLE mt5_trades ADD COLUMN no_partial INTEGER DEFAULT 0")
    ''')
    assert gc.extract_added_columns(src) == [("mt5_trades", "no_partial INTEGER DEFAULT 0")]


# --------------------------------------------------------------------------- telegram


def test_extract_callbacks_prefixes_from_literals_and_checks():
    src = textwrap.dedent('''
        a = {'text': "x", 'callback_data': f"sig_tp:{h}:{s}"}
        b = {'text': "y", 'callback_data': "stat_winrate"}
        if d.startswith("mt5_open:") and is_admin:
            pass
        if d == "today_signals":
            pass
        if data.startswith(("pay_ok:", "pay_no:")):
            pass
    ''')
    assert gc.extract_callbacks(src) == [
        "mt5_open:", "pay_no:", "pay_ok:", "sig_tp:", "stat_winrate", "today_signals",
    ]


def test_extract_menu_buttons_reads_text_labels():
    src = textwrap.dedent('''
        kb = [[{'text': "📋 Bugungi Signallar"}, {"text": "📈 Oylik P&L"}], [{'text': "🔙 Asosiy Menyu"}]]
        other = {'text': f"dinamik {x}"}
    ''')
    assert gc.extract_menu_buttons(src) == ["📈 Oylik P&L", "📋 Bugungi Signallar", "🔙 Asosiy Menyu"]


# --------------------------------------------------------------------------- sozlamalar


def test_extract_db_settings_marks_computed_defaults_as_dynamic():
    src = textwrap.dedent('''
        a = db.get_setting("mt5_auto_quality", default_q)
        b = db.get_setting("mt5_auto_quality", str(default_q))
        c = db.get_setting("mt5_enabled")
    ''')
    assert gc.extract_db_settings(src) == [
        ("mt5_auto_quality", "dinamik"), ("mt5_enabled", "None"),
    ]


def test_extract_db_settings_with_defaults():
    src = textwrap.dedent('''
        a = self.db.get_setting("mt5_auto_trade", "OFF")
        b = db.get_setting('mt5_tp_split', "ON")
        c = self.db.get_setting("ai_provider", "GEMINI")
        d = db.get_setting(key_var, "x")
    ''')
    assert gc.extract_db_settings(src) == [
        ("ai_provider", "'GEMINI'"), ("mt5_auto_trade", "'OFF'"), ("mt5_tp_split", "'ON'"),
    ]


def test_extract_cfg_keys_covers_the_call_shapes_used_in_the_repo():
    src = textwrap.dedent('''
        self.smc = config.get('smc') or {}
        x = self.smc.get('min_quality')
        y = self._float(self.smc.get('ob_strength'), 1.5, minimum=0.1)
        z = self.cfg.get('smc', {}).get('closed_candle_only')
        w = (self.cfg.get('mtf') or {}).get('enabled', True)
        t = self.tp.get('tp1_mult')
        u = scan_cfg.get('concurrency', 3)
    ''')
    keys = gc.extract_cfg_keys(src)
    assert keys["smc"] == {"min_quality", "ob_strength", "closed_candle_only"}
    assert keys["mtf"] == {"enabled"}
    assert keys["tp"] == {"tp1_mult"}


def test_extract_cfg_keys_ignores_event_dicts_and_flask_session():
    src = textwrap.dedent('''
        c = news.get('country')
        t = session.get('logged')
        b = news_cfg.get('block_signals', True)
        s = scan_cfg.get('concurrency', 3)
        r = self.cfg.get('session', {}).get('enabled')
    ''')
    keys = gc.extract_cfg_keys(src)
    assert keys == {"news": {"block_signals"}, "scan": {"concurrency"}, "session": {"enabled"}}


def test_extract_menu_buttons_decodes_escapes_and_skips_messages():
    src = (
        "a = {'text': \"\\U0001F6A8 PANIC\"}\n"
        "b = {'text': \"...\"}\n"
        "c = {'text': \"" + "uzun xabar " * 8 + "\"}\n"
        "d = {'text': \"Faqat adminlar uchun.\"}\n"
    )
    assert gc.extract_menu_buttons(src) == ["\U0001F6A8 PANIC"]


def test_extract_env_vars_finds_getenv_and_environ_get():
    src = textwrap.dedent('''
        a = os.getenv("TELEGRAM_BOT_TOKEN")
        b = os.environ.get('MT5_LOGIN', '')
        c = os.getenv(name)
    ''')
    assert gc.extract_env_vars(src) == ["MT5_LOGIN", "TELEGRAM_BOT_TOKEN"]


# --------------------------------------------------------------------------- bloklar


def test_apply_blocks_replaces_between_markers_only_and_is_idempotent():
    doc = "oldin\n<!-- AUTO:a -->\neski\n<!-- /AUTO:a -->\nkeyin\n<!-- AUTO:b -->\n<!-- /AUTO:b -->\n"
    new = gc.apply_blocks(doc, {"a": "YANGI", "b": "B1\nB2"})
    assert new == (
        "oldin\n<!-- AUTO:a -->\nYANGI\n<!-- /AUTO:a -->\nkeyin\n"
        "<!-- AUTO:b -->\nB1\nB2\n<!-- /AUTO:b -->\n"
    )
    assert gc.apply_blocks(new, {"a": "YANGI", "b": "B1\nB2"}) == new


def test_apply_blocks_requires_markers_for_every_block():
    with pytest.raises(KeyError, match="zzz"):
        gc.apply_blocks("matn\n", {"zzz": "x"})


def test_stale_blocks_lists_names_that_differ():
    doc = "<!-- AUTO:a -->\nA\n<!-- /AUTO:a -->\n<!-- AUTO:b -->\nB\n<!-- /AUTO:b -->\n"
    assert gc.stale_blocks(doc, {"a": "A", "b": "BOSHQA"}) == ["b"]
    assert gc.stale_blocks(doc, {"a": "A", "b": "B"}) == []


def test_render_all_is_deterministic(tmp_path):
    _write(tmp_path, "core/x.py", '"""X."""\ndef f(a): pass\n')
    _write(tmp_path, "utils/database.py", 'q = "CREATE TABLE IF NOT EXISTS t (id INTEGER)"\n')
    assert gc.render_all(tmp_path) == gc.render_all(tmp_path)
    assert set(gc.render_all(tmp_path)) == set(gc.BLOCK_NAMES)


# --------------------------------------------------------------------------- haqiqiy repo


DOC_PATH = BASE / "GENETIK_KOD.md"

REQUIRED_HEADINGS = [
    "## 0. Qanday ishlatiladi",
    "## 1. Maqsad va chegaralar",
    "## 2. Texnologiyalar va ishga tushirish",
    "## 3. Papka tuzilmasi va modullar",
    "## 4. Sozlamalar (.env, settings.yaml, bazadagi sozlamalar)",
    "## 5. Ma'lumotlar bazasi",
    "## 6. Signal hayoti: skanerdan natijagacha",
    "## 7. Algoritmlar va formulalar",
    "## 8. MT5 savdo oqimi va himoyalar",
    "## 9. Telegram interfeysi",
    "## 10. Invariantlar (buzilmasligi shart)",
    "## 11. Noldan tiklash tartibi (TDD)",
    "## 12. Tekshirib bo'lmaydigan joylar",
]


def test_genetic_code_file_exists_and_has_every_required_section():
    assert DOC_PATH.is_file(), "GENETIK_KOD.md yo'q"
    text = DOC_PATH.read_text(encoding="utf-8")
    missing = [h for h in REQUIRED_HEADINGS if h not in text]
    assert not missing, f"GENETIK_KOD.md da bo'limlar yo'q: {missing}"


def test_genetic_code_auto_blocks_match_the_code():
    text = DOC_PATH.read_text(encoding="utf-8")
    stale = gc.stale_blocks(text, gc.render_all(BASE))
    assert not stale, (
        f"GENETIK_KOD.md AUTO bloklari koddan eskirgan: {stale}. "
        "Yangilash: python scripts/genetic_index.py --write"
    )


def test_genetic_code_is_free_of_secrets():
    text = DOC_PATH.read_text(encoding="utf-8")
    import re
    assert not re.search(r"\b\d{8,10}:[A-Za-z0-9_-]{30,}\b", text), "Telegram token ko'rinishi"
    assert not re.search(r"AIza[0-9A-Za-z_-]{30,}", text), "Gemini kalit ko'rinishi"
    assert not re.search(r"sk-[A-Za-z0-9]{20,}", text), "API kalit ko'rinishi"


# OS o'zgaruvchilari: bot ularni o'qiydi, lekin .env da berilmaydi.
ENV_EXAMPLE_SKIP = {"COMPUTERNAME", "PYTHONANYWHERE_DOMAIN"}


def test_env_example_names_every_env_variable_the_code_reads():
    """.env.example kod o'qiydigan hamma muhit o'zgaruvchisi NOMINI beradi (qiymatsiz)."""
    example = (BASE / ".env.example").read_text(encoding="utf-8")
    names = set()
    for line in example.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            names.add(line.split("=", 1)[0].strip())
    used = set()
    for rel in gc.list_python_files(BASE):
        used.update(gc.extract_env_vars((BASE / rel).read_text(encoding="utf-8", errors="replace")))
    missing = sorted(used - names - ENV_EXAMPLE_SKIP)
    assert not missing, f".env.example da yo'q: {missing}"


def test_env_example_has_no_real_looking_values():
    for line in (BASE / ".env.example").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            value = line.split("=", 1)[1].strip()
            assert value in ("", "logs/bot_data.db"), f"qiymat bor: {line.split('=')[0]}"
