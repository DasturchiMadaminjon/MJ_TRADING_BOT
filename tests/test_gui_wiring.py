"""mj_trading_admin.py / mj_trading_client.py yordamchi modullarga ULANGANMI (tkinter'siz tekshiruv).

Tkinter sinov muhitida bo'lmasligi mumkin, shuning uchun fayllar `ast` bilan o'qiladi: yordamchi
funksiyalar (`explain_http_error`, `launcher_path.find_launcher`) faqat yozilgani yetarli emas --
GUI ularni haqiqatan chaqirishi shart (aks holda xom HTML / "bot.bat topilmadi" qaytib keladi).
"""

import ast
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent


def _tree(name):
    src = (BASE / name).read_text(encoding="utf-8")
    return src, ast.parse(src)


def _calls(tree, func_name):
    """`func_name(...)` yoki `x.func_name(...)` chaqiruvlari soni."""
    n = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if (isinstance(f, ast.Name) and f.id == func_name) or (
                isinstance(f, ast.Attribute) and f.attr == func_name
            ):
                n += 1
    return n


def test_admin_panel_explains_http_errors_instead_of_showing_raw_html():
    src, tree = _tree("mj_trading_admin.py")
    assert "from utils.admin_errors import explain_http_error" in src
    # Har /admin/* so'rovi (litsenziyalar, status, sozlamalarni saqlash, yangilash) javobni tushuntiradi.
    assert _calls(tree, "explain_http_error") >= 4
    # Eski xatti-harakat: serverning xom matnini (HTML) to'g'ridan-to'g'ri dialogga chiqarish.
    assert 'messagebox.showerror("Xato", r.text)' not in src


def test_admin_panel_checks_status_before_parsing_json_on_every_admin_call():
    src, tree = _tree("mj_trading_admin.py")
    assert src.count("status_code != 200") >= 3


def test_client_launch_uses_launcher_search_not_a_bare_bot_bat_check():
    src, tree = _tree("mj_trading_client.py")
    assert "from utils import launcher_path" in src
    assert _calls(tree, "find_launcher") == 1
    assert _calls(tree, "not_found_message") == 1
    assert 'os.path.exists("bot.bat")' not in src
    assert '"bot.bat fayli topilmadi."' not in src


def test_client_starts_the_launcher_from_its_own_folder_and_handles_os_errors():
    src, _ = _tree("mj_trading_client.py")
    assert "cwd=os.path.dirname(path)" in src
    assert "except OSError" in src


def test_both_gui_files_compile():
    for name in ("mj_trading_admin.py", "mj_trading_client.py"):
        compile((BASE / name).read_text(encoding="utf-8"), name, "exec")
