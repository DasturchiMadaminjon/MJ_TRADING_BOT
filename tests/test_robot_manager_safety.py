"""utils/robot_manager.py: begona jarayonni o'ldirmaslik, robotga sir bermaslik."""

import pytest

from utils import robot_manager as rm
from utils.database import DatabaseManager


@pytest.fixture
def mgr(tmp_path):
    db = DatabaseManager(str(tmp_path / "t.db"))
    return rm.RobotManager(
        db, robots_dir=str(tmp_path / "robots"), logs_dir=str(tmp_path / "logs")
    )


def running_robot(mgr, pid=4242):
    ok, _ = mgr.save_python_robot(b"print(1)\n", "my bot.py")
    assert ok
    rid = mgr.list_robots()[0]["id"]
    mgr.db._execute_query(
        "UPDATE robots SET status = 'RUNNING', pid = ? WHERE id = ?", (pid, rid)
    )
    return rid


def status_of(mgr, rid):
    return mgr.get_robot(rid)["status"], mgr.get_robot(rid)["pid"]


def test_stop_does_not_kill_a_process_that_is_not_the_robot(mgr, monkeypatch):
    rid = running_robot(mgr)
    killed = []
    monkeypatch.setattr(rm, "_cmdline_of", lambda pid: "python3 /srv/other_service.py")
    monkeypatch.setattr(rm, "_terminate", lambda pid: killed.append(pid))
    ok, msg = mgr.stop_python_robot(rid)
    assert killed == []
    assert status_of(mgr, rid) == ("STOPPED", 0)
    assert "PID" in msg


def test_stop_kills_the_matching_process(mgr, monkeypatch):
    rid = running_robot(mgr)
    killed = []
    monkeypatch.setattr(rm, "_cmdline_of", lambda pid: "python3 robots/my_bot.py")
    monkeypatch.setattr(rm, "_terminate", lambda pid: killed.append(pid))
    ok, _ = mgr.stop_python_robot(rid)
    assert ok and killed == [4242]
    assert status_of(mgr, rid) == ("STOPPED", 0)


def test_stop_when_the_process_is_already_gone(mgr, monkeypatch):
    rid = running_robot(mgr)
    killed = []
    monkeypatch.setattr(rm, "_cmdline_of", lambda pid: None)
    monkeypatch.setattr(rm, "_terminate", lambda pid: killed.append(pid))
    ok, _ = mgr.stop_python_robot(rid)
    assert ok and killed == []
    assert status_of(mgr, rid) == ("STOPPED", 0)


def test_secret_variables_are_removed_from_the_robot_environment():
    base = {
        "PATH": "/usr/bin",
        "SystemRoot": "C:\\Windows",
        "HOME": "/home/x",
        "DB_PATH": "logs/bot_data.db",
        "TELEGRAM_BOT_TOKEN": "t",
        "GEMINI_API_KEYS": "k",
        "CLAUDE_API_KEY": "k",
        "TG_API_HASH": "h",
        "WEBHOOK_SECRET": "s",
        "DASHBOARD_PASSWORD": "p",
        "MT5_PASSWORD": "p",
    }
    env = rm._robot_env(base)
    assert set(env) == {"PATH", "SystemRoot", "HOME", "DB_PATH"}


def test_started_robot_does_not_inherit_secrets(mgr, monkeypatch):
    rid = running_robot(mgr, pid=0)
    mgr.db._execute_query("UPDATE robots SET status = 'STOPPED' WHERE id = ?", (rid,))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "super-secret-token")
    monkeypatch.setenv("WEBHOOK_SECRET", "another-secret")
    seen = {}

    class FakeProc:
        pid = 31337

    def fake_popen(cmd, **kwargs):
        seen.update(kwargs)
        return FakeProc()

    monkeypatch.setattr(rm.subprocess, "Popen", fake_popen)
    ok, _ = mgr.start_python_robot(rid)
    assert ok
    assert "TELEGRAM_BOT_TOKEN" not in seen["env"]
    assert "WEBHOOK_SECRET" not in seen["env"]
    assert "PATH" in seen["env"]
