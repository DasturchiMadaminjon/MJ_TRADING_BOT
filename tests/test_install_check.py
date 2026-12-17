"""utils/install_check.py — o'rnatilgan fayllar to'plamini tekshirish.

Maqsad: "bot ishlamadi" bo'lganda sababni bitta buyruq bilan topish
(yetishmayotgan fayl, eski versiya, import xatosi, paket, .env).
"""

from pathlib import Path

import pytest

from utils import install_check as ic

REPO_ROOT = Path(__file__).resolve().parents[1]


def _write(root: Path, rel: str, text: str = "") -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# ── Yetishmayotgan fayllar ───────────────────────────────────────────────────


def test_missing_file_names_file_and_zip(tmp_path):
    problems = ic.find_missing_files(tmp_path)
    spread = [p for p in problems if "utils/spread_guard.py" in p.text]
    assert spread, "spread_guard.py yetishmasa xato berilishi kerak"
    assert spread[0].level == ic.ERROR
    assert "titan_signal_fix.zip" in spread[0].fix


def test_real_tree_has_all_required_files():
    assert ic.find_missing_files(REPO_ROOT) == []


def test_every_required_file_has_a_zip_label():
    assert all(
        label.endswith(".zip") or label == ic.BASE
        for label in ic.REQUIRED_FILES.values()
    )


# ── Eski versiya (fayl bor, lekin yangi emas) ────────────────────────────────


def test_real_tree_has_no_stale_files():
    assert ic.find_stale_files(REPO_ROOT) == []


def test_stale_file_is_detected(tmp_path):
    _write(tmp_path, "utils/mt5_client.py", "# eski versiya, hech narsa yo'q\n")
    problems = ic.find_stale_files(tmp_path)
    assert len(problems) == 1
    assert "utils/mt5_client.py" in problems[0].text
    assert "titan_wave_c.zip" in problems[0].fix
    assert problems[0].level == ic.ERROR


def test_absent_file_is_not_reported_as_stale(tmp_path):
    assert ic.find_stale_files(tmp_path) == []


def test_every_marker_belongs_to_a_required_file():
    assert set(ic.VERSION_MARKERS) <= set(ic.REQUIRED_FILES)


# ── Import tekshiruvi ────────────────────────────────────────────────────────


def test_import_problem_reports_the_failing_name(tmp_path):
    _write(tmp_path, "utils/__init__.py")
    _write(tmp_path, "bot.py", "from utils import spread_guard\n")
    problem = ic.find_import_problem(tmp_path, module="bot")
    assert problem is not None
    assert "spread_guard" in problem.text
    assert problem.level == ic.ERROR


def test_import_ok_returns_none(tmp_path):
    _write(tmp_path, "bot.py", "VALUE = 1\n")
    assert ic.find_import_problem(tmp_path, module="bot") is None


def test_import_problem_redacts_bot_token(tmp_path):
    token = "123456789:" + "A" * 35
    _write(
        tmp_path, "bot.py", f"raise RuntimeError('url https://x/bot{token}/getMe')\n"
    )
    problem = ic.find_import_problem(tmp_path, module="bot")
    assert problem is not None
    assert token not in problem.text


def test_import_problem_has_timeout_message(tmp_path):
    _write(tmp_path, "bot.py", "import time\ntime.sleep(30)\n")
    problem = ic.find_import_problem(tmp_path, module="bot", timeout=1)
    assert problem is not None
    assert "vaqt" in problem.text.lower()


# ── Paketlar ─────────────────────────────────────────────────────────────────


def test_missing_package_gives_pip_name():
    def finder(name):
        return None if name == "yaml" else object()

    problems = ic.find_missing_packages(finder=finder)
    assert len(problems) == 1
    assert problems[0].level == ic.ERROR
    assert "pip install PyYAML" in problems[0].fix


def test_all_packages_present_gives_no_problem():
    assert ic.find_missing_packages(finder=lambda name: object()) == []


def test_metatrader_missing_is_only_a_warning():
    def finder(name):
        return None if name == "MetaTrader5" else object()

    problems = ic.find_missing_packages(finder=finder)
    assert len(problems) == 1
    assert problems[0].level == ic.WARNING


# ── .env ─────────────────────────────────────────────────────────────────────


def test_missing_token_is_a_warning(tmp_path):
    problems = ic.find_env_problems(tmp_path, environ={})
    assert any("TELEGRAM_BOT_TOKEN" in p.text for p in problems)
    assert all(p.level == ic.WARNING for p in problems)


def test_token_in_dotenv_file_is_found_and_never_printed(tmp_path):
    _write(tmp_path, ".env", "TELEGRAM_BOT_TOKEN=supersecret999\nGEMINI_API_KEYS=k1\n")
    problems = ic.find_env_problems(tmp_path, environ={})
    report = ic.render_report(problems)
    assert not any("TELEGRAM_BOT_TOKEN" in p.text for p in problems)
    assert "supersecret999" not in report


def test_token_in_environment_counts(tmp_path):
    env = {"TELEGRAM_BOT_TOKEN": "x", "GEMINI_API_KEYS": "y"}
    assert ic.find_env_problems(tmp_path, environ=env) == []


def test_comment_and_blank_lines_in_dotenv_are_ignored(tmp_path):
    _write(tmp_path, ".env", "# TELEGRAM_BOT_TOKEN=abc\n\nGEMINI_API_KEYS=k\n")
    problems = ic.find_env_problems(tmp_path, environ={})
    assert any("TELEGRAM_BOT_TOKEN" in p.text for p in problems)


@pytest.mark.parametrize(
    "line", ["TELEGRAM_BOT_TOKEN=", 'TELEGRAM_BOT_TOKEN=""', "TELEGRAM_BOT_TOKEN=' '"]
)
def test_empty_value_in_dotenv_counts_as_missing(tmp_path, line):
    _write(tmp_path, ".env", line + "\nGEMINI_API_KEYS=k\n")
    problems = ic.find_env_problems(tmp_path, environ={})
    assert any("TELEGRAM_BOT_TOKEN" in p.text for p in problems)


def test_export_prefix_and_quotes_in_dotenv_are_understood(tmp_path):
    _write(tmp_path, ".env", 'export TELEGRAM_BOT_TOKEN="abc"\nGEMINI_API_KEYS=k\n')
    assert ic.find_env_problems(tmp_path, environ={}) == []


# ── watchdog ─────────────────────────────────────────────────────────────────


def test_missing_watchdog_is_a_warning(tmp_path):
    problems = ic.find_launcher_problems(tmp_path)
    assert len(problems) == 1
    assert "watchdog.py" in problems[0].text
    assert problems[0].level == ic.WARNING


def test_present_watchdog_has_no_problem(tmp_path):
    _write(tmp_path, "watchdog.py", "# kuzatuvchi\n")
    assert ic.find_launcher_problems(tmp_path) == []


# ── Hisobot va chiqish kodi ──────────────────────────────────────────────────


def test_report_lists_errors_before_warnings():
    problems = [
        ic.Problem(ic.WARNING, "ogohlantirish matni", "tuzatish 1"),
        ic.Problem(ic.ERROR, "xato matni", "tuzatish 2"),
    ]
    report = ic.render_report(problems)
    assert report.index("xato matni") < report.index("ogohlantirish matni")
    assert "tuzatish 2" in report


def test_report_without_problems_says_ok():
    assert "muammo topilmadi" in ic.render_report([]).lower()


def test_main_returns_1_when_there_is_an_error(tmp_path, capsys):
    code = ic.main(["--skip-imports", "--skip-packages"], root=tmp_path)
    assert code == 1
    assert "spread_guard.py" in capsys.readouterr().out


def test_main_returns_0_when_only_warnings(capsys):
    # haqiqiy daraxt: fayllar to'liq; watchdog.py/.env tashqarida bo'lishi mumkin
    code = ic.main(["--skip-imports", "--skip-packages"], root=REPO_ROOT)
    capsys.readouterr()
    assert code == 0


@pytest.mark.parametrize("flag", ["--skip-imports", "--skip-packages"])
def test_main_accepts_skip_flags(flag, tmp_path):
    assert ic.main([flag, "--skip-imports", "--skip-packages"], root=tmp_path) in (0, 1)
