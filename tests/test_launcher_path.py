"""utils/launcher_path.py: mijoz ilovasi bot ishga tushirgichini (bat) topishi.

Holat: ilova "bot.bat fayli topilmadi" dedi — repoda fayl `bot_bat.bat`/`bot_start.bat`
nomida, ilova esa faqat joriy papkadagi `bot.bat` ni qidirardi (EXE boshqa papkadan
ishga tushsa ham topolmasdi).
"""

import os

from utils import launcher_path as lp


def touch(d, name):
    p = d / name
    p.write_text("@echo off\n", encoding="utf-8")
    return str(p)


def test_finds_bot_bat_first(tmp_path):
    touch(tmp_path, "bot_start.bat")
    want = touch(tmp_path, "bot.bat")
    assert lp.find_launcher([str(tmp_path)]) == want


def test_falls_back_to_the_repo_names(tmp_path):
    want = touch(tmp_path, "bot_bat.bat")
    assert lp.find_launcher([str(tmp_path)]) == want


def test_bot_start_is_found_when_nothing_else_exists(tmp_path):
    want = touch(tmp_path, "bot_start.bat")
    assert lp.find_launcher([str(tmp_path)]) == want


def test_earlier_directory_wins(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    touch(b, "bot.bat")
    want = touch(a, "bot_start.bat")
    assert lp.find_launcher([str(a), str(b)]) == want


def test_returns_none_when_nothing_found(tmp_path):
    assert lp.find_launcher([str(tmp_path), str(tmp_path / "missing")]) is None


def test_search_dirs_include_app_dir_cwd_and_two_parents_without_duplicates(tmp_path):
    app = tmp_path / "dist" / "MJ_TRADING"
    app.mkdir(parents=True)
    dirs = lp.search_dirs(app_dir=str(app), cwd=str(app))
    assert dirs[0] == str(app)
    assert str(tmp_path / "dist") in dirs and str(tmp_path) in dirs
    assert len(dirs) == len(set(dirs))


def test_launcher_in_project_root_is_found_from_a_nested_exe_folder(tmp_path):
    want = touch(tmp_path, "bot_bat.bat")
    app = tmp_path / "dist" / "MJ_TRADING"
    app.mkdir(parents=True)
    assert lp.find_launcher(lp.search_dirs(app_dir=str(app), cwd=str(app))) == want


def test_not_found_message_lists_names_and_folders(tmp_path):
    msg = lp.not_found_message([str(tmp_path)])
    assert "bot.bat" in msg and "bot_start.bat" in msg and str(tmp_path) in msg
    assert os.linesep in msg or "\n" in msg
