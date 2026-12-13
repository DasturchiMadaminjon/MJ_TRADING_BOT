import os

import pytest

# Grafik testlari Tk oynasiz (Agg) ishlashi uchun
os.environ.setdefault("MPLBACKEND", "Agg")


@pytest.fixture(autouse=True)
def _isolated_test_db(tmp_path, monkeypatch):
    """Har bir test uchun alohida vaqtinchalik DB (real logs/bot_data.db ga tegmaydi)."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test_bot_data.db"))
