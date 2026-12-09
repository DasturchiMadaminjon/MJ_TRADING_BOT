import os
import sys
import shutil
import py_compile
import subprocess
import logging
from typing import Tuple, List, Dict, Optional

logger = logging.getLogger(__name__)

try:
    import MetaTrader5 as mt5
except ImportError:
    mt5 = None


class RobotManager:
    """
    .ex5 / .mq5 (MT5 Expert Advisor) va .py savdo robotlarini yuklash,
    tekshirish, ishga tushirish, to'xtatish va Magic Number bo'yicha kuzatish.
    """

    def __init__(self, db, robots_dir: str = "robots", logs_dir: str = "logs/robots"):
        self.db = db
        self.robots_dir = robots_dir
        self.logs_dir = logs_dir
        os.makedirs(self.robots_dir, exist_ok=True)
        os.makedirs(self.logs_dir, exist_ok=True)
        self._init_table()

    def _init_table(self):
        self.db._execute_query(
            """
            CREATE TABLE IF NOT EXISTS robots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE,
                robot_type TEXT,
                file_path TEXT,
                symbol TEXT,
                timeframe TEXT,
                magic_number INTEGER,
                max_lot REAL DEFAULT 0.20,
                status TEXT DEFAULT 'STOPPED',
                pid INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

    def _next_magic(self) -> int:
        rows = self.db._execute_query(
            "SELECT COALESCE(MAX(magic_number), 273000) FROM robots", (), is_fetch=True
        )
        return int(rows[0][0]) + 1 if rows else 273001

    def _mt5_experts_dir(self) -> Optional[str]:
        if mt5 is None:
            return None
        try:
            if mt5.initialize():
                t_info = mt5.terminal_info()
                if t_info and getattr(t_info, "data_path", None):
                    target = os.path.join(t_info.data_path, "MQL5", "Experts", "TitanRobots")
                    os.makedirs(target, exist_ok=True)
                    return target
        except Exception as e:
            logger.warning(f"MT5 data_path olishda xato: {e}")
        return None

    def save_python_robot(
        self, file_bytes: bytes, filename: str, symbol: str = "XAU/USD", timeframe: str = "15m", max_lot: float = 0.20
    ) -> Tuple[bool, str]:
        safe_name = os.path.basename(filename).replace(" ", "_")
        if not safe_name.endswith(".py"):
            return False, "Faqat .py fayl qabul qilinadi."

        dest = os.path.join(self.robots_dir, safe_name)
        with open(dest, "wb") as f:
            f.write(file_bytes)

        try:
            py_compile.compile(dest, doraise=True)
        except py_compile.PyCompileError as e:
            os.remove(dest)
            return False, f"Python sintaksis xatosi:\n<code>{e}</code>"

        magic = self._next_magic()
        self.db._execute_query(
            """
            INSERT OR REPLACE INTO robots (name, robot_type, file_path, symbol, timeframe, magic_number, max_lot, status, pid)
            VALUES (?, 'PYTHON', ?, ?, ?, ?, ?, 'STOPPED', 0)
            """,
            (safe_name, dest, symbol, timeframe, magic, float(max_lot)),
        )
        return True, f"✅ Python robot saqlandi: <b>{safe_name}</b> (Magic: <code>{magic}</code>)"

    def save_mt5_ea(
        self, file_bytes: bytes, filename: str, symbol: str = "XAU/USD", timeframe: str = "15m", max_lot: float = 0.20
    ) -> Tuple[bool, str]:
        safe_name = os.path.basename(filename).replace(" ", "_")
        if not (safe_name.endswith(".ex5") or safe_name.endswith(".mq5")):
            return False, "Faqat .ex5 yoki .mq5 fayl qabul qilinadi."

        experts_dir = self._mt5_experts_dir()
        if not experts_dir:
            experts_dir = os.path.join(self.robots_dir, "mt5_ea")
            os.makedirs(experts_dir, exist_ok=True)

        dest = os.path.join(experts_dir, safe_name)
        with open(dest, "wb") as f:
            f.write(file_bytes)

        compiled_note = ""
        if safe_name.endswith(".mq5") and mt5 is not None:
            t_info = mt5.terminal_info()
            if t_info and getattr(t_info, "path", None):
                metaeditor = os.path.join(t_info.path, "metaeditor64.exe")
                if os.path.exists(metaeditor):
                    subprocess.run([metaeditor, f"/compile:{dest}"], timeout=25)
                    ex5_path = dest[:-4] + ".ex5"
                    if os.path.exists(ex5_path):
                        dest = ex5_path
                        compiled_note = "\n⚙️ .mq5 muvaffaqiyatli .ex5 ga kompilyatsiya qilindi."

        magic = self._next_magic()
        self.db._execute_query(
            """
            INSERT OR REPLACE INTO robots (name, robot_type, file_path, symbol, timeframe, magic_number, max_lot, status, pid)
            VALUES (?, 'MT5_EA', ?, ?, ?, ?, ?, 'READY', 0)
            """,
            (safe_name, dest, symbol, timeframe, magic, float(max_lot)),
        )
        return True, (
            f"✅ MT5 EA joylandi: <b>{safe_name}</b>\n"
            f"📁 Papka: <code>{dest}</code>\n"
            f"🔢 Magic: <code>{magic}</code>{compiled_note}"
        )

    def start_python_robot(self, robot_id: int) -> Tuple[bool, str]:
        rows = self.db._execute_query(
            "SELECT name, robot_type, file_path, status, pid FROM robots WHERE id = ?",
            (int(robot_id),), is_fetch=True,
        )
        if not rows:
            return False, "Robot topilmadi."
        name, rtype, fpath, status, pid = rows[0]
        if rtype != "PYTHON":
            return False, "MT5 EA ni MetaTrader 5 terminalida grafikga qo'ying."
        if not os.path.exists(fpath):
            return False, f"Fayl topilmadi: {fpath}"

        log_file = os.path.join(self.logs_dir, f"{name}.log")
        lf = open(log_file, "a", encoding="utf-8")
        proc = subprocess.Popen([sys.executable, fpath], stdout=lf, stderr=lf)
        self.db._execute_query(
            "UPDATE robots SET status = 'RUNNING', pid = ? WHERE id = ?",
            (int(proc.pid), int(robot_id)),
        )
        return True, f"▶️ <b>{name}</b> ishga tushdi (PID: <code>{proc.pid}</code>)."

    def stop_python_robot(self, robot_id: int) -> Tuple[bool, str]:
        rows = self.db._execute_query(
            "SELECT name, pid FROM robots WHERE id = ?",
            (int(robot_id),), is_fetch=True,
        )
        if not rows:
            return False, "Robot topilmadi."
        name, pid = rows[0]
        if pid and int(pid) > 0:
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
                else:
                    os.kill(int(pid), 9)
            except Exception as e:
                logger.warning(f"Robot to'xtatishda xato: {e}")

        self.db._execute_query(
            "UPDATE robots SET status = 'STOPPED', pid = 0 WHERE id = ?",
            (int(robot_id),),
        )
        return True, f"⏹ <b>{name}</b> to'xtatildi."

    def list_robots(self) -> List[Dict]:
        rows = self.db._execute_query(
            "SELECT id, name, robot_type, symbol, timeframe, magic_number, max_lot, status, pid FROM robots ORDER BY id DESC",
            (), is_fetch=True,
        ) or []
        return [
            {
                "id": r[0], "name": r[1], "type": r[2], "symbol": r[3],
                "timeframe": r[4], "magic": r[5], "max_lot": r[6],
                "status": r[7], "pid": r[8],
            }
            for r in rows
        ]

    def get_robot_logs(self, robot_id: int, lines: int = 25) -> str:
        rows = self.db._execute_query("SELECT name FROM robots WHERE id = ?", (int(robot_id),), is_fetch=True)
        if not rows:
            return "Robot topilmadi."
        log_file = os.path.join(self.logs_dir, f"{rows[0][0]}.log")
        if not os.path.exists(log_file):
            return "Hozircha loglar yo'q."
        with open(log_file, "r", encoding="utf-8", errors="ignore") as f:
            tail = f.readlines()[-lines:]
        return "".join(tail) or "Log bo'sh."

    def get_robot(self, robot_id: int) -> Optional[Dict]:
        rows = self.db._execute_query(
            "SELECT id, name, robot_type, symbol, timeframe, magic_number, max_lot, status, pid, file_path FROM robots WHERE id = ?",
            (int(robot_id),), is_fetch=True,
        )
        if not rows:
            return None
        r = rows[0]
        return {
            "id": r[0], "name": r[1], "type": r[2], "symbol": r[3],
            "timeframe": r[4], "magic": r[5], "max_lot": r[6],
            "status": r[7], "pid": r[8], "file_path": r[9],
        }

    def toggle_ea_status(self, robot_id: int) -> Tuple[bool, str]:
        rob = self.get_robot(robot_id)
        if not rob:
            return False, "Robot topilmadi."
        new_st = "PAUSED" if rob["status"] in ("READY", "RUNNING") else "READY"
        self.db._execute_query("UPDATE robots SET status = ? WHERE id = ?", (new_st, int(robot_id)))
        return True, f"🤖 <b>#{rob['id']} {rob['name']}</b> holati: <b>{new_st}</b>"

    def delete_robot(self, robot_id: int) -> Tuple[bool, str]:
        rob = self.get_robot(robot_id)
        if not rob:
            return False, "Robot topilmadi."
        if rob["type"] == "PYTHON" and rob["status"] == "RUNNING":
            self.stop_python_robot(robot_id)
        fpath = rob.get("file_path") or ""
        if fpath and os.path.exists(fpath):
            try:
                os.remove(fpath)
            except Exception:
                pass
        self.db._execute_query("DELETE FROM robots WHERE id = ?", (int(robot_id),))
        return True, f"🗑 <b>#{rob['id']} {rob['name']}</b> o'chirildi."