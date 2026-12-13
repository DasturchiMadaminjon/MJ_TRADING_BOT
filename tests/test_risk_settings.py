"""utils/risk_settings va scripts/risk_guard_settings.py: risk sozlamalarini
ko'rish/o'zgartirish (Telegram menyusiga tegmasdan)."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from utils import risk_settings as rs

ROOT = Path(__file__).resolve().parent.parent


class DictDB:
    def __init__(self, **initial):
        self.data = dict(initial)

    def get_setting(self, key, default=""):
        return self.data.get(key, default)

    def set_setting(self, key, value):
        self.data[key] = str(value)


def test_defaults_are_reported_when_nothing_saved():
    values = rs.get_all(DictDB())
    assert values == {
        "daily_dd": "3.0",
        "max_risk": "3.0",
        "open_risk": "6.0",
        "precheck": "1",
        "max_pos_per_symbol": "1",
        "weekly_dd": "6.0",
        "total_dd": "12.0",
    }


def test_saved_values_override_defaults():
    db = DictDB(mt5_max_open_risk_pct="9")
    assert rs.get_all(db)["open_risk"] == "9"


@pytest.mark.parametrize(
    "alias,raw,stored",
    [
        ("open_risk", "8", "8.0"),
        ("open_risk", "0", "0.0"),
        ("open_risk", "7,5", "7.5"),
        ("daily_dd", "2", "2.0"),
        ("max_risk", "1.5", "1.5"),
        ("precheck", "0", "0"),
        ("precheck", "1", "1"),
    ],
)
def test_valid_values_are_saved_normalised(alias, raw, stored):
    db = DictDB()
    ok, msg = rs.set_value(db, alias, raw)
    assert ok, msg
    assert db.data[rs.KEYS[alias][0]] == stored


@pytest.mark.parametrize(
    "alias,raw",
    [
        ("open_risk", "abc"),
        ("open_risk", "-1"),
        ("open_risk", "101"),
        ("daily_dd", "0"),  # 0 hamma savdoni bloklab qo'yardi
        ("daily_dd", "51"),
        ("max_risk", "0"),
        ("precheck", "2"),
        ("precheck", "yes"),
        ("unknown", "1"),
        ("open_risk", "nan"),
    ],
)
def test_invalid_values_are_rejected_and_nothing_saved(alias, raw):
    db = DictDB()
    ok, msg = rs.set_value(db, alias, raw)
    assert not ok and msg
    assert db.data == {}


def test_render_lists_all_keys_with_values():
    text = rs.render(DictDB(mt5_max_open_risk_pct="8"))
    for alias in rs.KEYS:
        assert alias in text
    assert "8" in text


def test_main_without_args_shows_values(capsys):
    assert rs.main([], DictDB()) == 0
    assert "open_risk" in capsys.readouterr().out


def test_main_sets_value(capsys):
    db = DictDB()
    assert rs.main(["open_risk", "8"], db) == 0
    assert db.data["mt5_max_open_risk_pct"] == "8.0"
    assert "8.0" in capsys.readouterr().out


def test_main_bad_value_returns_error_code(capsys):
    db = DictDB()
    assert rs.main(["open_risk", "abc"], db) == 2
    assert db.data == {}
    assert capsys.readouterr().err


def test_main_wrong_arg_count_returns_error_code(capsys):
    assert rs.main(["open_risk"], DictDB()) == 2
    assert rs.main(["a", "b", "c"], DictDB()) == 2


def test_script_roundtrip_with_real_database(tmp_path):
    db_file = tmp_path / "bot.db"
    env = {**os.environ, "DB_PATH": str(db_file)}
    script = ROOT / "scripts" / "risk_guard_settings.py"

    set_run = subprocess.run(
        [sys.executable, str(script), "open_risk", "9"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert set_run.returncode == 0, set_run.stderr

    show_run = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert show_run.returncode == 0, show_run.stderr
    line = next(ln for ln in show_run.stdout.splitlines() if "open_risk" in ln)
    assert "9.0" in line
