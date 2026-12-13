"""ShadowJournal har ulanishni yopishi kerak.

Python 3.11+ da yopilmagan sqlite3.Connection o'zining statement keshi bilan halqa
hosil qiladi: u funksiya tugaganda emas, faqat keyingi GC da yopiladi. Shu orada
Windows fayl ochiq deb hisoblaydi va vaqtinchalik papkani o'chirish WinError 32 beradi.
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, List

import pytest

from utils import shadow_journal as sj

NOW = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> Iterator[List[Any]]:
    """sqlite3.connect ni kuzatadi: ochilgan ulanishlar (havola ushlab turiladi)."""
    real_connect = sqlite3.connect
    seen: List[Any] = []

    def tracking_connect(*args: Any, **kwargs: Any) -> Any:
        conn = real_connect(*args, **kwargs)
        seen.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracking_connect)
    yield seen
    for conn in seen:
        try:
            conn.close()
        except sqlite3.Error:
            pass


def still_open(conn: Any) -> bool:
    """Ulanish hamon ochiqmi (yopilgan ulanishda execute ProgrammingError beradi)."""
    try:
        conn.execute("SELECT 1")
    except sqlite3.ProgrammingError:
        return False
    return True


def test_constructor_leaves_no_connection_open(
    tmp_path: Path, opened: List[Any]
) -> None:
    sj.ShadowJournal(str(tmp_path / "shadow.db"))
    assert opened, "ulanish ochilmadi: test o'z ma'nosini yo'qotdi"
    assert [c for c in opened if still_open(c)] == []


def test_constructor_still_creates_the_schema(tmp_path: Path) -> None:
    path = str(tmp_path / "shadow.db")
    sj.ShadowJournal(path)
    assert sj.ShadowJournal(path).recent(5) == []


def test_record_and_read_leave_no_connection_open(
    tmp_path: Path, opened: List[Any]
) -> None:
    journal = sj.ShadowJournal(str(tmp_path / "shadow.db"))
    journal.record_signal(
        symbol="EUR/USD",
        direction="buy",
        timeframe="1h",
        entry=1.1,
        sl=1.09,
        tp1=1.12,
        ai_verdict="APPROVE",
        now=NOW,
    )
    assert len(journal.recent(5)) == 1
    assert [c for c in opened if still_open(c)] == []
