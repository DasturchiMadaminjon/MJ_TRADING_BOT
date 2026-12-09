#!/usr/bin/env python3
"""bot_watchdog.py - dasturni 24/7 ishlatish uchun nazoratchi (watchdog).

Nima qiladi
-----------
* Dasturni (run.py, main.py, bot/main.py yoki `-m paket.modul`) fonda ishga
  tushiradi;
* dastur yiqilsa yoki qotib qolsa (log uzoq vaqt chiqmasa) o'zi qayta ishga
  tushiradi. Kutish vaqti 3s, 6s, 12s ... 120s gacha oshadi; dastur barqaror
  ishlasa, qayta 3s dan boshlanadi;
* dasturning barcha chiqishini (stdout va stderr) `logs/<nom>.log` fayliga UTF-8
  da yozadi (5 MB x 5 ta aylanma fayl). Watchdog xabarlari `[WATCHDOG]` belgisi
  bilan;
* faqat standart kutubxona ishlatadi, qo'shimcha o'rnatish kerak emas.

Nega `watchdog.py` emas: PyPI'dagi mashhur `watchdog` kutubxonasi bilan nom
to'qnashmasligi uchun.

Buyruqlar (loyiha ildizida)
---------------------------
    python bot_watchdog.py start run.py        fonda ishga tushirish (konsolsiz)
    python bot_watchdog.py start -m bot.main   modul sifatida
    python bot_watchdog.py start run.py -- --mode live
                                               `--` dan keyingisi dasturga beriladi
    python bot_watchdog.py status              holat
    python bot_watchdog.py logs -f             jonli jurnal
                                               (-n 100: oxirgi 100 qator, -e: xatolar)
    python bot_watchdog.py restart             oxirgi sozlamalar bilan qayta yoqish
    python bot_watchdog.py stop                to'xtatish
    python bot_watchdog.py run run.py          oldingi planda (sinash; Ctrl+C - stop)

Chiqish kodlari: 0 yaxshi, 1 xato, 2 noto'g'ri buyruq yoki fayl yo'q,
3 ishlamayapti (status), 4 allaqachon ishlayapti, 5 watchdog taslim bo'ldi
(--max-restarts oshdi).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable, List, Optional, Tuple

IS_WINDOWS = os.name == "nt"
HERE = Path(__file__).resolve().parent

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_NOT_RUNNING = 3
EXIT_ALREADY_RUNNING = 4
EXIT_GAVE_UP = 5

ERROR_RE = re.compile(
    r"(?i)\b(error|critical|fatal|traceback|exception)\b|\[WATCHDOG\]"
)


# --------------------------------------------------------------------- umumiy
def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def fmt_duration(seconds: float) -> str:
    seconds = int(max(0, seconds))
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    if days:
        return f"{days} kun {hours} soat {minutes} daqiqa"
    if hours:
        return f"{hours} soat {minutes} daqiqa"
    if minutes:
        return f"{minutes} daqiqa {secs} soniya"
    return f"{secs} soniya"


def compute_delay(fails: int, base: float, maximum: float) -> float:
    """`fails` ta yiqilishdan keyingi kutish: base, 2*base, 4*base ... maximum."""
    if fails <= 0:
        return 0.0
    return min(maximum, base * (2 ** min(fails - 1, 30)))


class Backoff:
    """Tez-tez yiqilsa kutishni oshiradi; `stable_after` soniya ishlasa, tiklaydi."""

    def __init__(self, base: float, maximum: float, stable_after: float) -> None:
        self.base = base
        self.maximum = maximum
        self.stable_after = stable_after
        self.fails = 0

    def next_delay(self, uptime: float) -> float:
        if uptime >= self.stable_after:
            self.fails = 0
        self.fails += 1
        return compute_delay(self.fails, self.base, self.maximum)


def _is_zombie(pid: int) -> bool:
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            data = fh.read()
    except OSError:
        return False
    state = data.rsplit(b")", 1)[-1].split()[:1]
    return state == [b"Z"]


def _pid_alive_windows(pid: int) -> bool:
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetExitCodeProcess.restype = wintypes.BOOL
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return (
            ctypes.get_last_error() == 5
        )  # ACCESS_DENIED: jarayon bor, lekin bizniki emas
    try:
        code = wintypes.DWORD()
        if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259  # STILL_ACTIVE
    finally:
        k32.CloseHandle(handle)


def pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if IS_WINDOWS:
        try:
            return _pid_alive_windows(pid)
        except Exception:
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return not _is_zombie(pid)


def has_console() -> bool:
    """Windows: bu jarayon konsolga (yashirin bo'lsa ham) ulanganmi?"""
    if not IS_WINDOWS:
        return True
    try:
        import ctypes

        buf = (ctypes.c_uint * 4)()
        return ctypes.windll.kernel32.GetConsoleProcessList(buf, 4) > 0
    except Exception:
        return True


def kill_tree(pid: int) -> None:
    """Jarayonni va uning bolalarini majburan to'xtatadi."""
    if not pid or pid <= 0:
        return
    if IS_WINDOWS:
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=20,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass
        return
    for killer in (
        lambda: os.killpg(pid, signal.SIGKILL),
        lambda: os.kill(pid, signal.SIGKILL),
    ):
        try:
            killer()
            return
        except (ProcessLookupError, PermissionError):
            continue
        except OSError:
            continue


def terminate_process(proc: subprocess.Popen, grace: float) -> None:
    """Avval muloyim signal (Windows: CTRL_BREAK, Linux: SIGTERM), keyin majburan."""
    if proc.poll() is None:
        try:
            if IS_WINDOWS:
                proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
            else:
                os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            pass
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            pass
    if proc.poll() is None:
        kill_tree(proc.pid)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass


class KillOnCloseJob:
    """Windows: watchdog har qanday yo'l bilan o'lsa (taskkill /F, yiqilish),
    dastur ham o'ladi.

    Aks holda dastur yetim bo'lib ishlayveradi, keyingi `start` esa ikkinchi
    nusxani ochadi (savdo botida bu ikki marta bitim ochish xavfi). Job Object
    yopilganda Windows undagi barcha jarayonlarni o'zi to'xtatadi.
    """

    def __init__(self) -> None:
        import ctypes
        from ctypes import wintypes

        class IoCounters(ctypes.Structure):
            _fields_ = [
                (name, ctypes.c_ulonglong)
                for name in (
                    "ReadOperationCount",
                    "WriteOperationCount",
                    "OtherOperationCount",
                    "ReadTransferCount",
                    "WriteTransferCount",
                    "OtherTransferCount",
                )
            ]

        class BasicLimits(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimits),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateJobObjectW.restype = wintypes.HANDLE
        k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        k32.SetInformationJobObject.restype = wintypes.BOOL
        k32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
        ]
        k32.AssignProcessToJobObject.restype = wintypes.BOOL
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._k32 = k32
        self._ctypes = ctypes

        handle = k32.CreateJobObjectW(None, None)
        if not handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW")
        limits = ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE
        ok = k32.SetInformationJobObject(
            handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)
        )  # 9 = JobObjectExtendedLimitInformation
        if not ok:
            k32.CloseHandle(handle)
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject")
        self._handle = handle

    def assign(self, proc: subprocess.Popen) -> None:
        if not self._k32.AssignProcessToJobObject(
            self._handle, int(proc._handle)  # type: ignore[attr-defined]
        ):
            raise OSError(self._ctypes.get_last_error(), "AssignProcessToJobObject")

    def close(self) -> None:
        if self._handle:
            self._k32.CloseHandle(self._handle)
            self._handle = None


def read_pid(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass  # Windows: fayl o'qilayotgan bo'lishi mumkin - keyingi safar yoziladi


def remove_quietly(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


# ------------------------------------------------------------------- jurnal
class SafeRotatingFileHandler(RotatingFileHandler):
    """Windows'da fayl boshqa dastur (masalan `Get-Content -Wait`) tomonidan ochiq
    bo'lsa, nomini o'zgartirib bo'lmaydi. Oddiy RotatingFileHandler shunda qatorni
    yo'qotadi va har safar xato beradi. Bu variant aylantirishni keyinroqqa
    qoldiradi va yozishni davom ettiradi.
    """

    RETRY_AFTER = 60.0

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._blocked_until = 0.0

    def shouldRollover(self, record) -> int:
        if time.monotonic() < self._blocked_until:
            return 0
        return super().shouldRollover(record)

    def doRollover(self) -> None:
        try:
            super().doRollover()
        except OSError:
            self._blocked_until = time.monotonic() + self.RETRY_AFTER
            if self.stream is None:
                self.stream = self._open()


def tail_lines(path: Path, count: int) -> List[str]:
    """Fayldagi oxirgi `count` qatorni qaytaradi (katta faylni to'liq o'qimaydi)."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            block = 64 * 1024
            data = b""
            pos = size
            while pos > 0 and data.count(b"\n") <= count:
                step = min(block, pos)
                pos -= step
                fh.seek(pos)
                data = fh.read(step) + data
    except OSError:
        return []
    text = data.decode("utf-8", "replace")
    lines = text.splitlines()
    if pos > 0 and lines:
        lines = lines[1:]  # birinchi qator kesilgan bo'lishi mumkin
    return lines[-count:] if count > 0 else []


def filter_errors(lines: List[str]) -> List[str]:
    return [line for line in lines if ERROR_RE.search(line)]


def follow(
    path: Path,
    emit: Callable[[str], None],
    stop: threading.Event,
    poll: float = 0.5,
    errors_only: bool = False,
) -> None:
    """`tail -f`: yangi qatorlarni `emit` ga beradi. Fayl aylantirilsa davom etadi.
    Faylni har safar ochib-yopadi, shuning uchun Windows'da jurnal aylanishiga
    xalaqit bermaydi.
    """
    try:
        st = path.stat()
        pos, ino = st.st_size, st.st_ino
    except OSError:
        pos, ino = 0, None
    buf = b""
    while not stop.is_set():
        try:
            st = path.stat()
        except OSError:
            stop.wait(poll)
            continue
        if ino is not None and (st.st_ino != ino or st.st_size < pos):
            pos, buf = 0, b""
        ino = st.st_ino
        if st.st_size > pos:
            try:
                with open(path, "rb") as fh:
                    fh.seek(pos)
                    data = fh.read()
                    pos = fh.tell()
            except OSError:
                data = b""
            *lines, buf = (buf + data).split(b"\n")
            for raw in lines:
                line = raw.decode("utf-8", "replace").rstrip("\r")
                if not errors_only or ERROR_RE.search(line):
                    emit(line)
        stop.wait(poll)


# ----------------------------------------------------------------- sozlamalar
@dataclass
class Paths:
    log: Path
    pid: Path
    status: Path
    stop: Path
    cmd: Path


def make_paths(log_dir: Path, name: str) -> Paths:
    log_dir = Path(log_dir)
    return Paths(
        log=log_dir / f"{name}.log",
        pid=log_dir / f"{name}.pid",
        status=log_dir / f"{name}.status.json",
        stop=log_dir / f"{name}.stop",
        cmd=log_dir / f"{name}.cmd.json",
    )


@dataclass
class Options:
    target: str = ""
    module: bool = False
    child_args: List[str] = field(default_factory=list)
    name: str = "bot"
    log_dir: Path = HERE / "logs"
    cwd: Path = HERE
    base_delay: float = 3.0
    max_delay: float = 120.0
    stable_after: float = 120.0
    max_restarts: int = 0
    stall_timeout: float = 0.0
    grace: float = 10.0
    stop_on_clean_exit: bool = False
    echo: bool = False
    poll: float = 0.5
    settle: float = 3.0
    max_bytes: int = 5 * 1024 * 1024
    backups: int = 5

    def to_json(self) -> dict:
        data = asdict(self)
        data["log_dir"] = str(self.log_dir)
        data["cwd"] = str(self.cwd)
        return data

    @classmethod
    def from_json(cls, data: dict) -> "Options":
        known = {f.name for f in fields(cls)}
        opts = cls(**{k: v for k, v in data.items() if k in known})
        opts.log_dir = Path(opts.log_dir)
        opts.cwd = Path(opts.cwd)
        return opts

    def script_path(self) -> Path:
        path = Path(self.target)
        return path if path.is_absolute() else Path(self.cwd) / path

    def validate(self) -> Optional[str]:
        if not self.target:
            return "Ishga tushiriladigan fayl ko'rsatilmagan. Masalan: start run.py"
        if self.module:
            return None
        if not self.script_path().is_file():
            return (
                f"Fayl topilmadi: {self.script_path()}\n"
                "Dasturning kirish faylini ko'rsating (run.py, main.py, bot/main.py) "
                "yoki -m paket.modul."
            )
        return None


def build_run_argv(opts: Options) -> List[str]:
    """`start` fonda `run` ni shu sozlamalar bilan ishga tushirishi uchun argv."""
    argv = [
        opts.target,
        "--name",
        opts.name,
        "--log-dir",
        str(opts.log_dir),
        "--cwd",
        str(opts.cwd),
        "--base-delay",
        str(opts.base_delay),
        "--max-delay",
        str(opts.max_delay),
        "--stable-after",
        str(opts.stable_after),
        "--max-restarts",
        str(opts.max_restarts),
        "--stall-timeout",
        str(opts.stall_timeout),
        "--grace",
        str(opts.grace),
        "--poll",
        str(opts.poll),
        "--max-bytes",
        str(opts.max_bytes),
        "--backups",
        str(opts.backups),
        "--no-echo",
    ]
    if opts.module:
        argv.append("--module")
    if opts.stop_on_clean_exit:
        argv.append("--stop-on-clean-exit")
    if opts.child_args:
        argv += ["--", *opts.child_args]
    return argv


# ------------------------------------------------------------- nazoratchi
class Supervisor:
    def __init__(self, opts: Options, install_signals: bool = False) -> None:
        self.o = opts
        self.paths = make_paths(Path(opts.log_dir), opts.name)
        self._install_signals = install_signals
        self._stop_event = threading.Event()
        self._last_output = time.monotonic()
        self._logger: Optional[logging.Logger] = None
        self._handler: Optional[SafeRotatingFileHandler] = None
        self._job: Optional[KillOnCloseJob] = None
        self._job_failed = False
        self._echo = opts.echo
        self._status: dict = {
            "name": opts.name,
            "watchdog_pid": os.getpid(),
            "child_pid": 0,
            "state": "starting",
            "restarts": 0,
            "last_exit_code": None,
            "watchdog_started": time.time(),
            "child_started": 0.0,
            "target": ("-m " if opts.module else "") + opts.target,
            "log": str(self.paths.log),
        }

    # ---- jurnal va holat
    def _open_log(self) -> None:
        self.paths.log.parent.mkdir(parents=True, exist_ok=True)
        handler = SafeRotatingFileHandler(
            self.paths.log,
            maxBytes=self.o.max_bytes,
            backupCount=self.o.backups,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger = logging.Logger(f"bot_watchdog.{self.o.name}")
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)
        self._handler, self._logger = handler, logger

    def _close_log(self) -> None:
        if self._handler is not None:
            self._handler.close()
        self._handler = self._logger = None

    def _line(self, text: str) -> None:
        if self._logger is not None:
            self._logger.info(text)
        if self._echo:
            try:
                print(text, flush=True)
            except (OSError, ValueError, UnicodeError, AttributeError):
                self._echo = False

    def _say(self, text: str) -> None:
        self._line(f"{now_str()} [WATCHDOG] {text}")

    def _set_status(self, state: str, **extra) -> None:
        self._status.update(extra)
        self._status["state"] = state
        write_json_atomic(self.paths.status, self._status)

    # ---- signallar
    def _hook_signals(self) -> list:
        if (
            not self._install_signals
            or threading.current_thread() is not threading.main_thread()
        ):
            return []
        names = ["SIGINT", "SIGTERM", "SIGBREAK"]
        saved = []
        for name in names:
            sig = getattr(signal, name, None)
            if sig is None:
                continue
            try:
                saved.append(
                    (sig, signal.signal(sig, lambda *_a: self._stop_event.set()))
                )
            except (ValueError, OSError):
                continue
        return saved

    @staticmethod
    def _restore_signals(saved: list) -> None:
        for sig, handler in saved:
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError, TypeError):
                pass

    def _stop_requested(self) -> bool:
        return self._stop_event.is_set() or self.paths.stop.exists()

    # ---- dasturni ishga tushirish
    def _launch(self) -> Optional[Tuple[subprocess.Popen, threading.Thread]]:
        o = self.o
        cmd = [sys.executable, "-u"]
        cmd += ["-m", o.target] if o.module else [str(o.script_path())]
        cmd += list(o.child_args)
        env = os.environ.copy()
        env.update(PYTHONUNBUFFERED="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        root = str(Path(o.cwd))
        env["PYTHONPATH"] = (
            root + os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else root
        )
        kwargs: dict = {}
        if IS_WINDOWS:
            flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
            if not has_console():
                flags |= getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
            kwargs["creationflags"] = flags
        else:
            kwargs["start_new_session"] = True
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=root,
                env=env,
                **kwargs,
            )
        except OSError as exc:
            self._say(f"Dasturni ishga tushirib bo'lmadi: {exc}")
            return None
        self._last_output = time.monotonic()
        self._attach_job(proc)
        pump = threading.Thread(target=self._pump, args=(proc,), daemon=True)
        pump.start()
        self._set_status("running", child_pid=proc.pid, child_started=time.time())
        self._say(f"Dastur ishga tushdi (PID {proc.pid}): {' '.join(cmd[2:])}")
        return proc, pump

    def _attach_job(self, proc: subprocess.Popen) -> None:
        """Windows: dasturni Job Object ga bog'laydi (watchdog o'lsa, u ham o'ladi)."""
        if not IS_WINDOWS or self._job_failed:
            return
        try:
            if self._job is None:
                self._job = KillOnCloseJob()
            self._job.assign(proc)
        except Exception as exc:  # himoya ishlamasa ham dastur ishlashi kerak
            self._job_failed = True
            self._say(
                f"Ogohlantirish: Job Object yaratilmadi ({exc}). Watchdog majburan "
                "o'ldirilsa, dastur yetim qolishi mumkin."
            )

    def _pump(self, proc: subprocess.Popen) -> None:
        try:
            for raw in iter(proc.stdout.readline, b""):
                self._last_output = time.monotonic()
                self._line(raw.decode("utf-8", "replace").rstrip("\r\n"))
        except (OSError, ValueError):
            pass

    def _wait(self, proc: subprocess.Popen) -> Tuple[str, Optional[int]]:
        o = self.o
        while True:
            rc = proc.poll()
            if rc is not None:
                return "exit", rc
            if self._stop_requested():
                terminate_process(proc, o.grace)
                return "stop", proc.returncode
            idle = time.monotonic() - self._last_output
            if o.stall_timeout and idle > o.stall_timeout:
                self._say(
                    f"Dastur qotib qoldi: {idle:.0f} soniyadan beri log yo'q. "
                    "To'xtatilmoqda."
                )
                terminate_process(proc, o.grace)
                return "stall", proc.returncode
            self._stop_event.wait(o.poll)

    def _finish(self, proc: subprocess.Popen, pump: threading.Thread) -> None:
        terminate_process(proc, 1.0)
        pump.join(timeout=3)
        try:
            proc.stdout.close()
        except (OSError, ValueError):
            pass

    def _sleep(self, seconds: float) -> bool:
        """Qayta ishga tushirishdan oldin kutadi. To'xtatish so'ralsa True qaytaradi."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self._stop_requested():
                return True
            self._stop_event.wait(
                min(self.o.poll, max(0.0, deadline - time.monotonic()))
            )
        return self._stop_requested()

    # ---- asosiy sikl
    def run(self) -> int:
        problem = self.o.validate()
        if problem:
            print(problem, file=sys.stderr)
            return EXIT_USAGE
        self.paths.log.parent.mkdir(parents=True, exist_ok=True)
        other = read_pid(self.paths.pid)
        if other and pid_alive(other):
            print(
                f"Watchdog '{self.o.name}' allaqachon ishlayapti (PID {other}). "
                "To'xtatish: stop",
                file=sys.stderr,
            )
            return EXIT_ALREADY_RUNNING
        self.paths.pid.write_text(str(os.getpid()), encoding="utf-8")
        remove_quietly(self.paths.stop)
        write_json_atomic(self.paths.cmd, self.o.to_json())
        self._open_log()
        saved = self._hook_signals()
        try:
            return self._loop()
        finally:
            self._restore_signals(saved)
            if self._job is not None:
                self._job.close()
            self._set_status("stopped")
            remove_quietly(self.paths.pid)
            remove_quietly(self.paths.stop)
            self._close_log()

    def _loop(self) -> int:
        o = self.o
        backoff = Backoff(o.base_delay, o.max_delay, o.stable_after)
        restarts = 0
        self._say(f"Watchdog ishga tushdi (PID {os.getpid()}).")
        while True:
            started = time.monotonic()
            launched = self._launch()
            if launched is None:
                reason, rc = "launch_failed", None
            else:
                proc, pump = launched
                reason, rc = self._wait(proc)
                self._finish(proc, pump)
            uptime = time.monotonic() - started

            if reason == "stop":
                self._say("To'xtatish so'raldi. Dastur to'xtatildi.")
                return EXIT_OK
            if reason == "exit" and rc == 0 and o.stop_on_clean_exit:
                self._say("Dastur xatosiz tugadi (kod=0). Watchdog to'xtaydi.")
                return EXIT_OK

            restarts += 1
            self._set_status("backoff", restarts=restarts, last_exit_code=rc)
            if o.max_restarts and restarts > o.max_restarts:
                self._say(
                    f"{o.max_restarts} ta qayta ishga tushirish limiti tugadi. "
                    "Watchdog taslim bo'ldi."
                )
                return EXIT_GAVE_UP
            delay = backoff.next_delay(uptime)
            why = {
                "exit": f"Dastur yopildi (kod={rc})",
                "stall": "Dastur qotib qoldi",
                "launch_failed": "Dastur ishga tushmadi",
            }.get(reason, reason)
            self._say(
                f"{why}; ishlagan vaqti {uptime:.0f}s. "
                f"{delay:g}s dan keyin qayta ishga tushiriladi (#{restarts})."
            )
            if self._sleep(delay):
                self._say("To'xtatish so'raldi.")
                return EXIT_OK


# ------------------------------------------------------------------ buyruqlar
def _spawn_detached(argv: List[str]) -> None:
    kwargs: dict = {}
    if IS_WINDOWS:
        kwargs["creationflags"] = getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200
        ) | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        **kwargs,
    )


def cmd_run(opts: Options) -> int:
    return Supervisor(opts, install_signals=True).run()


def _print_log_tail(paths: Paths, count: int = 15) -> None:
    lines = tail_lines(paths.log, count)
    if lines:
        print("--- jurnalning oxirgi qatorlari ---")
        for line in lines:
            print(line)


def cmd_start(opts: Options) -> int:
    problem = opts.validate()
    if problem:
        print(problem, file=sys.stderr)
        return EXIT_USAGE
    paths = make_paths(Path(opts.log_dir), opts.name)
    existing = read_pid(paths.pid)
    if existing and pid_alive(existing):
        print(f"Allaqachon ishlayapti (watchdog PID {existing}). Holat: status")
        return EXIT_OK
    Path(opts.log_dir).mkdir(parents=True, exist_ok=True)
    remove_quietly(paths.status)
    script = str(Path(__file__).resolve())
    _spawn_detached([sys.executable, script, "run", *build_run_argv(opts)])

    deadline = time.monotonic() + 15
    up = False
    while time.monotonic() < deadline:
        pid = read_pid(paths.pid)
        status = read_json(paths.status)
        if pid and pid_alive(pid) and status.get("child_pid"):
            up = True
            break
        time.sleep(0.2)
    if not up:
        print("Watchdog ishga tushmadi.", file=sys.stderr)
        _print_log_tail(paths)
        return EXIT_FAIL
    time.sleep(max(0.0, opts.settle))
    status = read_json(paths.status)
    pid = read_pid(paths.pid)
    if not (pid and pid_alive(pid)) or status.get("state") != "running":
        print(
            "Watchdog ishga tushdi, lekin dastur darrov yiqildi. Jurnalni ko'ring:",
            file=sys.stderr,
        )
        _print_log_tail(paths)
        return EXIT_FAIL
    print(
        f"Ishga tushdi. Watchdog PID {pid}, dastur PID {status.get('child_pid')}.\n"
        f"Jurnal: {paths.log}\n"
        "Jonli ko'rish: logs -f    Holat: status    To'xtatish: stop"
    )
    return EXIT_OK


def cmd_stop(opts: Options, timeout: float) -> int:
    paths = make_paths(Path(opts.log_dir), opts.name)
    pid = read_pid(paths.pid)
    status = read_json(paths.status)
    child = int(status.get("child_pid") or 0)
    if not (pid and pid_alive(pid)):
        remove_quietly(paths.pid)
        remove_quietly(paths.stop)
        print("Ishlamayapti (to'xtatadigan jarayon yo'q).")
        return EXIT_OK
    paths.stop.write_text("1", encoding="utf-8")
    print(f"To'xtatish so'raldi (watchdog PID {pid})...")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and pid_alive(pid):
        time.sleep(0.2)
    if pid_alive(pid):
        print("Muloyim to'xtatish ishlamadi, majburan to'xtatilmoqda.", file=sys.stderr)
        kill_tree(pid)
        if child and pid_alive(child):
            kill_tree(child)
        time.sleep(0.5)
        remove_quietly(paths.pid)
        remove_quietly(paths.stop)
    if pid_alive(pid):
        print(
            "[XATO] To'xtatib bo'lmadi. Administrator huquqi kerak bo'lishi mumkin.",
            file=sys.stderr,
        )
        return EXIT_FAIL
    print("To'xtatildi.")
    return EXIT_OK


def cmd_restart(opts: Options, timeout: float) -> int:
    paths = make_paths(Path(opts.log_dir), opts.name)
    saved = read_json(paths.cmd)
    if not saved:
        print(
            "Saqlangan sozlama yo'q. Avval start bilan ishga tushiring.",
            file=sys.stderr,
        )
        return EXIT_USAGE
    previous = Options.from_json(saved)
    previous.echo = False
    rc = cmd_stop(opts, timeout)
    if rc != EXIT_OK:
        return rc
    return cmd_start(previous)


def cmd_status(opts: Options) -> int:
    paths = make_paths(Path(opts.log_dir), opts.name)
    pid = read_pid(paths.pid)
    st = read_json(paths.status)
    alive = bool(pid and pid_alive(pid))
    now = time.time()
    if alive:
        state = st.get("state")
        label = (
            "ISHLAYAPTI" if state == "running" else "QAYTA ISHGA TUSHIRISH KUTILMOQDA"
        )
        print(f"Holat       : {label}")
        print(
            f"Watchdog PID: {pid} "
            f"(ishlagan: {fmt_duration(now - st.get('watchdog_started', now))})"
        )
        child = st.get("child_pid") or 0
        if child:
            since = fmt_duration(now - (st.get("child_started") or now))
            print(f"Dastur PID  : {child} (joriy ishga tushishdan: {since})")
        print(f"Maqsad      : {st.get('target', '?')}")
        print(
            f"Qayta ishga tushirishlar: {st.get('restarts', 0)}, "
            f"oxirgi chiqish kodi: {st.get('last_exit_code')}"
        )
        print(f"Jurnal      : {paths.log}")
        tail = tail_lines(paths.log, 3)
        if tail:
            print("Oxirgi qatorlar:")
            for line in tail:
                print(f"  {line}")
        return EXIT_OK
    print("Holat       : TO'XTAGAN")
    if st:
        print(
            f"Oxirgi chiqish kodi: {st.get('last_exit_code')}, "
            f"qayta ishga tushirishlar: {st.get('restarts', 0)}"
        )
    print("Ishga tushirish: start <fayl.py>")
    return EXIT_NOT_RUNNING


def cmd_logs(opts: Options, lines: int, follow_mode: bool, errors_only: bool) -> int:
    paths = make_paths(Path(opts.log_dir), opts.name)
    if not paths.log.exists():
        print(
            f"Jurnal fayli yo'q: {paths.log}\nAvval start bilan ishga tushiring.",
            file=sys.stderr,
        )
        return EXIT_USAGE
    shown = tail_lines(paths.log, lines)
    if errors_only:
        shown = filter_errors(shown)
    for line in shown:
        print(line)
    if not follow_mode:
        return EXIT_OK
    stop = threading.Event()
    try:
        follow(paths.log, lambda s: print(s, flush=True), stop, 0.5, errors_only)
    except (KeyboardInterrupt, BrokenPipeError):
        stop.set()
    return EXIT_OK


# ------------------------------------------------------------------ CLI
def _utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(  # type: ignore[union-attr]
                encoding="utf-8", errors="replace"
            )
        except (AttributeError, ValueError, OSError):
            pass


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--name",
        default="bot",
        help="jarayon nomi (jurnal fayli shundan olinadi), standart: bot",
    )
    common.add_argument(
        "--log-dir", default="logs", help="jurnal papkasi, standart: logs"
    )

    launch = argparse.ArgumentParser(add_help=False)
    launch.add_argument(
        "target", help="kirish fayli (run.py, main.py, bot/main.py) yoki -m bilan modul"
    )
    launch.add_argument(
        "-m",
        "--module",
        action="store_true",
        help="target - modul nomi (python -m ...)",
    )
    launch.add_argument(
        "--cwd",
        default=str(HERE),
        help="dastur ishchi papkasi, standart: loyiha ildizi",
    )
    launch.add_argument(
        "--base-delay", type=float, default=3.0, help="birinchi kutish (s), standart 3"
    )
    launch.add_argument(
        "--max-delay",
        type=float,
        default=120.0,
        help="eng uzun kutish (s), standart 120",
    )
    launch.add_argument(
        "--stable-after",
        type=float,
        default=120.0,
        help="shuncha soniya ishlasa, kutish qayta 3s dan boshlanadi",
    )
    launch.add_argument("--max-restarts", type=int, default=0, help="0 = cheksiz")
    launch.add_argument(
        "--stall-timeout",
        type=float,
        default=0.0,
        help="shuncha soniya log chiqmasa, dastur qotgan deb qayta ishga "
        "tushiriladi (0 = o'chiq)",
    )
    launch.add_argument(
        "--grace",
        type=float,
        default=10.0,
        help="to'xtatishda majburlashdan oldin kutish (s)",
    )
    launch.add_argument(
        "--stop-on-clean-exit",
        action="store_true",
        help="dastur kod 0 bilan tugasa, qayta ishga tushirmaslik",
    )
    for hidden in ("--poll", "--settle"):
        launch.add_argument(
            hidden,
            type=float,
            default=0.5 if hidden == "--poll" else 3.0,
            help=argparse.SUPPRESS,
        )
    launch.add_argument(
        "--max-bytes", type=int, default=5 * 1024 * 1024, help=argparse.SUPPRESS
    )
    launch.add_argument("--backups", type=int, default=5, help=argparse.SUPPRESS)

    parser = argparse.ArgumentParser(
        prog="bot_watchdog.py",
        description="Dasturni 24/7 ishlatish nazoratchisi. "
        "`--` dan keyingi argumentlar dasturga beriladi.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser(
        "run", parents=[common, launch], help="oldingi planda ishga tushirish (sinash)"
    )
    run.add_argument("--no-echo", action="store_true", help=argparse.SUPPRESS)
    sub.add_parser("start", parents=[common, launch], help="fonda ishga tushirish")
    stop = sub.add_parser("stop", parents=[common], help="to'xtatish")
    stop.add_argument(
        "--timeout", type=float, default=30.0, help="muloyim to'xtatishni kutish (s)"
    )
    restart = sub.add_parser(
        "restart",
        parents=[common],
        help="oxirgi sozlamalar bilan qayta ishga tushirish",
    )
    restart.add_argument("--timeout", type=float, default=30.0)
    sub.add_parser("status", parents=[common], help="holatni ko'rsatish")
    logs = sub.add_parser("logs", parents=[common], help="jurnalni ko'rish")
    logs.add_argument(
        "-n", "--lines", type=int, default=50, help="oxirgi nechta qator (standart 50)"
    )
    logs.add_argument(
        "-f", "--follow", action="store_true", help="jonli kuzatish (Ctrl+C - chiqish)"
    )
    logs.add_argument(
        "-e", "--errors", action="store_true", help="faqat xato va watchdog xabarlari"
    )
    return parser


def _options_from(ns: argparse.Namespace, child_args: List[str]) -> Options:
    log_dir = Path(ns.log_dir)
    if not log_dir.is_absolute():
        log_dir = HERE / log_dir
    opts = Options(name=ns.name, log_dir=log_dir)
    if hasattr(ns, "target"):
        opts.target = ns.target
        opts.module = ns.module
        opts.cwd = Path(ns.cwd).resolve()
        opts.child_args = child_args
        opts.base_delay = ns.base_delay
        opts.max_delay = ns.max_delay
        opts.stable_after = ns.stable_after
        opts.max_restarts = ns.max_restarts
        opts.stall_timeout = ns.stall_timeout
        opts.grace = ns.grace
        opts.stop_on_clean_exit = ns.stop_on_clean_exit
        opts.poll = ns.poll
        opts.settle = ns.settle
        opts.max_bytes = ns.max_bytes
        opts.backups = ns.backups
    return opts


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    child_args: List[str] = []
    if "--" in argv:
        idx = argv.index("--")
        rest = idx + 1
        argv, child_args = argv[:idx], argv[rest:]
    _utf8_streams()
    ns = build_parser().parse_args(argv)
    opts = _options_from(ns, child_args)
    if ns.command == "run":
        opts.echo = not ns.no_echo
        return cmd_run(opts)
    if ns.command == "start":
        return cmd_start(opts)
    if ns.command == "stop":
        return cmd_stop(opts, ns.timeout)
    if ns.command == "restart":
        return cmd_restart(opts, ns.timeout)
    if ns.command == "status":
        return cmd_status(opts)
    return cmd_logs(opts, ns.lines, ns.follow, ns.errors)


if __name__ == "__main__":
    sys.exit(main())
