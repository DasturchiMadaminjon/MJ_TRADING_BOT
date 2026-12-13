"""conftest.py kafolatlari: grafik Tk ochmasin, test bazasi real bazaga tegmasin."""

import os
from pathlib import Path
from typing import Any, cast

from utils.database import DatabaseManager


def test_matplotlib_backend_is_agg_so_charts_never_start_tk() -> None:
    """MPLBACKEND=Agg bo'lmasa Windows'da Tk ishga tushadi: grafik testlari oyna
    ochadi va jarayon Tcl_AsyncDelete bilan izsiz o'chib qolishi mumkin."""
    assert os.environ.get("MPLBACKEND") == "Agg"


def test_default_database_is_a_temp_file_not_the_real_bot_db(tmp_path: Path) -> None:
    """DatabaseManager() yo'lsiz yaratilsa ham real logs/bot_data.db ishlatilmaydi."""
    db_path = os.environ.get("DB_PATH", "")
    assert db_path, "DB_PATH testda o'rnatilmagan"
    assert Path(db_path).resolve().is_relative_to(tmp_path.resolve())
    manager_cls = cast(Any, DatabaseManager)
    assert manager_cls().db_path == db_path
