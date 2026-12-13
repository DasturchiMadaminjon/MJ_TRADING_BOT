"""pytest.ini: pytest-asyncio async fixture lar uchun aniq loop doirasi o'rnatilgan.

Sozlama bo'lmasa pytest-asyncio har ishga tushirishda PytestDeprecationWarning chiqaradi
(`asyncio_default_fixture_loop_scope` is unset) va kelajak versiyalarda standart xulq
o'zgaradi. Aniq `function` doirasi hozirgi xatti-harakatni saqlaydi va ogohlantirishni
yo'qotadi.
"""

import configparser
from pathlib import Path

import pytest

INI_PATH = Path(__file__).resolve().parents[1] / "pytest.ini"
VALID_SCOPES = {"function", "class", "module", "package", "session"}
OPTION = "asyncio_default_fixture_loop_scope"


def _read_ini() -> configparser.ConfigParser:
    if not INI_PATH.is_file():
        pytest.fail(f"{INI_PATH.name} loyiha ildizida yo'q")
    parser = configparser.ConfigParser()
    parser.read(INI_PATH, encoding="utf-8")
    return parser


def test_pytest_ini_has_pytest_section() -> None:
    assert _read_ini().has_section("pytest")


def test_fixture_loop_scope_is_set_explicitly_to_a_valid_scope() -> None:
    value = _read_ini().get("pytest", OPTION, fallback="").strip()
    assert value in VALID_SCOPES, f"{OPTION} = {value!r}"
