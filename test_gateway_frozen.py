"""
ai_gateway.py ni .exe (PyInstaller) qilib yig'ish uchun yo'l qoidasi.

Oddiy ishga tushirishda .env va log fayli ai_gateway.py turgan papkada. PyInstaller exe sida esa __file__ vaqtinchalik
papkani (yoki _internal) ko'rsatadi, shuning uchun .env topilmay qolardi. Qoida: exe da .env va log EXE TURGAN papkada.
"""
import os
import sys
from pathlib import Path

import pytest

import ai_gateway as ag

_HERE = os.path.dirname(os.path.abspath(__file__))
BAT = os.path.join(_HERE, "build_exe.bat")


def test_resolve_base_dir_normal_run_is_script_folder():
    assert ag.resolve_base_dir() == Path(ag.__file__).resolve().parent


def test_resolve_base_dir_frozen_exe_uses_exe_folder(monkeypatch, tmp_path):
    exe = tmp_path / "ai_gateway.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert ag.resolve_base_dir() == tmp_path.resolve()


def test_base_dir_and_env_path_are_consistent():
    assert ag.ENV_PATH == ag.BASE_DIR / ".env"


@pytest.mark.skipif(not os.path.exists(BAT), reason="build_exe.bat shu papkada yo'q")
def test_build_script_has_required_pyinstaller_flags():
    text = open(BAT, encoding="utf-8", errors="replace").read()
    assert "PyInstaller" in text
    assert "--onefile" in text                                   # bitta exe
    assert "--collect-submodules uvicorn" in text                # uvicorn ichki modullari avtomatik topilmaydi
    assert "--name ai_gateway" in text and "ai_gateway.py" in text
    assert "--noconsole" not in text and "--windowed" not in text   # log oynasi ko'rinib turishi kerak


@pytest.mark.skipif(not os.path.exists(BAT), reason="build_exe.bat shu papkada yo'q")
def test_build_script_never_copies_the_env_file():
    """Kalitlar (.env) hech qachon dist/ papkasiga nusxalanmasin: u papka tasodifan ulashilib ketishi mumkin."""
    for line in open(BAT, encoding="utf-8", errors="replace").read().lower().splitlines():
        assert not ("copy" in line and ".env" in line), line
