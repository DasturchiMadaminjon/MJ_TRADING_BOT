"""utils/telegram.py: ikki hisob bilan ishlash.

- 1-Click: faqat FAOL hisob bitimi Auto-BU/Partial kuzatuviga yoziladi;
- BU / Yopish: hisob almashish atomik sessiyada, ulanmasa harakat QILINMAYDI.
TelegramNotifier.__init__ chetlab o'tiladi (og'ir bog'liqliklar kerak emas).
"""

import asyncio
import sys
import threading
import types
from contextlib import contextmanager

import pytest


def _import_telegram():
    try:
        from utils import telegram

        return telegram
    except ImportError:  # loyihaning og'ir modullari yo'q muhit (CI, sandbox)
        for name, attr in (
            ("utils.ai_engine", "AIEngine"),
            ("utils.database", "DatabaseManager"),
            ("utils.robot_manager", "RobotManager"),
        ):
            mod = types.ModuleType(name)
            setattr(mod, attr, object)
            sys.modules[name] = mod
        sys.modules.pop("utils.telegram", None)
        from utils import telegram

        return telegram


tg = _import_telegram()


class FakeDB:
    def __init__(self):
        self.trades = []
        self.logins = []

    def get_setting(self, key, default=""):
        return default

    def register_or_update_user(self, **kwargs):
        return None

    def get_user_status(self, uid):
        return "ACTIVE"

    def add_mt5_trade(self, *args, login=None):
        # haqiqiy DatabaseManager.add_mt5_trade(..., login=None) bilan bir xil imzo
        self.trades.append(args)
        self.logins.append(login)


class FakeMT5:
    def __init__(self, connect_ok=True, results=None):
        self.connect_ok = connect_ok
        self.results = results or []
        self.events = []

    @contextmanager
    def account_session(self, acc_id):
        self.events.append(("enter", acc_id))
        try:
            yield self.connect_ok, ("OK" if self.connect_ok else "Ulanmadi: parol")
        finally:
            self.events.append(("exit", acc_id))

    def move_to_breakeven(self, ticket):
        self.events.append(("bu", ticket))
        return True, "BU bajarildi"

    def close_position(self, ticket, volume=None):
        self.events.append(("close", ticket))
        return True, "Yopildi"

    def get_account_analytics(self, acc_id, days=30, restore_active=True):
        return {"connected": False, "error": "yo'q"}

    def open_trade_all_accounts(self, *args, **kwargs):
        return self.results


class DeadSession:
    def post(self, *args, **kwargs):
        raise RuntimeError("tarmoq yo'q")  # handler bu xatoni yutadi


def make_notifier(mt5):
    n = object.__new__(tg.TelegramNotifier)
    n.admins = ["111"]
    n.user_states, n.user_modules, n.temp_data = {}, {}, {}
    n.pending_trade_signals = {}
    n.base, n.proxy, n.token, n.cfg = "https://x", None, "t", {}
    n.lock = threading.Lock()
    n.db = FakeDB()
    n.mt5 = mt5
    n.sent = []

    async def send(text, cid=None, kb=None):
        n.sent.append(text)
        return True

    n.send = send
    return n


def press(n, data, tmp_path):
    update = {
        "update_id": 1,
        "callback_query": {"id": "c1", "data": data, "from": {"id": 111}},
    }
    asyncio.run(n.handle_update(update, {}, {}, DeadSession(), str(tmp_path / ".off")))


@pytest.mark.parametrize(
    "data, action", [("mt5_acc_close:2:55", "close"), ("mt5_acc_bu:2:55", "bu")]
)
def test_action_runs_inside_account_session(tmp_path, data, action):
    mt5 = FakeMT5()
    n = make_notifier(mt5)

    press(n, data, tmp_path)

    assert mt5.events == [("enter", 2), (action, 55), ("exit", 2)]


@pytest.mark.parametrize("data", ["mt5_acc_close:2:55", "mt5_acc_bu:2:55"])
def test_no_action_when_account_cannot_connect(tmp_path, data):
    mt5 = FakeMT5(connect_ok=False)
    n = make_notifier(mt5)

    press(n, data, tmp_path)

    assert mt5.events == [("enter", 2), ("exit", 2)]  # boshqa hisobga tegilmadi
    assert any("Ulanmadi: parol" in s for s in n.sent)


SIGNAL = {
    "symbol": "EUR/USD",
    "direction": "buy",
    "sl": 1.09,
    "tp1": 1.11,
    "tp2": 1.12,
    "lot": 0.01,
    "risk_pct": 2.0,
}


def ok(login, ticket, active):
    return {
        "login": login,
        "server": "S",
        "is_active": active,
        "ok": True,
        "ticket": ticket,
        "price": 1.1,
        "volume": 0.06,
    }


def test_one_click_tracks_only_active_account_trade(tmp_path):
    mt5 = FakeMT5(results=[ok(1001, 7, True), ok(1002, 8, False)])
    n = make_notifier(mt5)
    n.pending_trade_signals["abc"] = dict(SIGNAL)

    press(n, "mt5_open:abc", tmp_path)

    assert [t[0] for t in n.db.trades] == [7]
    assert n.db.logins == [1001]  # bitim FAOL hisob logini bilan yozildi
    text = "\n".join(n.sent)
    assert "1001" in text and "1002" in text and "faqat faol hisob" in text


def test_one_click_single_account_has_no_hint(tmp_path):
    mt5 = FakeMT5(results=[ok(1001, 7, True)])
    n = make_notifier(mt5)
    n.pending_trade_signals["abc"] = dict(SIGNAL)

    press(n, "mt5_open:abc", tmp_path)

    assert [t[0] for t in n.db.trades] == [7]
    assert n.db.logins == [1001]
    assert "faqat faol hisob" not in "\n".join(n.sent)
