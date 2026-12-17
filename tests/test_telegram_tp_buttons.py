"""utils/telegram.py: signal xabaridagi "TP1/TP2/TP3" va "3 ga bo'lib ochish" tugmalari.

core/manager.py tugmalarni `mt5_open_tp:<hash>:<1|2|3>` va `mt5_open_split:<hash>` callback'lari
bilan yuboradi; ularni qayta ishlash shu yerda tekshiriladi. TelegramNotifier.__init__ chetlab
o'tiladi (og'ir bog'liqliklar kerak emas).
"""

import asyncio
import threading

import pytest

from utils import telegram as tg

SIG = {
    "symbol": "EUR/USD", "direction": "sell", "sl": 1.0751,
    "tp1": 1.0569, "tp2": 1.0460, "tp3": 1.0315,
    "lot": 0.01, "risk_pct": 1.0,
}


class FakeDB:
    def __init__(self):
        self.trades = []

    def get_setting(self, key, default=""):
        return default

    def register_or_update_user(self, **kwargs):
        return None

    def get_user_status(self, uid):
        return "ACTIVE"

    def add_mt5_trade(self, *args, login=None, no_partial=False):
        self.trades.append({"args": args, "login": login, "no_partial": no_partial})


class FakeMT5:
    def __init__(self, split_results=None, single_results=None):
        self.split_results = split_results or []
        self.single_results = single_results or []
        self.split_calls = []
        self.single_calls = []

    def open_trade_split_all_accounts(self, *args, **kwargs):
        self.split_calls.append((args, kwargs))
        return self.split_results

    def open_trade_all_accounts(self, *args, **kwargs):
        self.single_calls.append((args, kwargs))
        return self.single_results


class DeadSession:
    def post(self, *args, **kwargs):
        raise RuntimeError("tarmoq yo'q")


def make_notifier(mt5, sig=None, is_admin=True):
    n = object.__new__(tg.TelegramNotifier)
    n.admins = ["111"] if is_admin else ["999"]
    n.user_states, n.user_modules, n.temp_data = {}, {}, {}
    n.pending_trade_signals = {"h1": dict(sig or SIG)}
    n.base, n.proxy, n.token, n.cfg = "https://x", None, "t", {}
    n.lock = threading.Lock()
    n.db = FakeDB()
    n.mt5 = mt5
    n.sent = []

    async def send(text, cid=None, kb=None):
        n.sent.append(text)
        return True

    async def flush():
        return None

    n.send = send
    n._flush_risk_alerts = flush
    return n


def press(n, data, tmp_path):
    update = {"update_id": 1, "callback_query": {"id": "c1", "data": data, "from": {"id": 111}}}
    asyncio.run(n.handle_update(update, {}, {}, DeadSession(), str(tmp_path / ".off")))


def leg(label, ticket, tp, volume=0.006, count=3, login=1001, active=True):
    return {
        "ok": True, "tp_label": label, "ticket": ticket, "tp": tp, "volume": volume,
        "price": 1.0674, "split_count": count, "login": login, "is_active": active,
    }


THREE = [leg("TP1", 11, 1.0569), leg("TP2", 12, 1.0460), leg("TP3", 13, 1.0315)]


# ── "3 ga bo'lib ochish" ──────────────────────────────────────────────────────

def test_split_button_sends_all_three_targets_with_signal_levels(tmp_path):
    mt5 = FakeMT5(split_results=THREE)
    n = make_notifier(mt5)

    press(n, "mt5_open_split:h1", tmp_path)

    (args, kwargs), = mt5.split_calls
    assert args[:4] == ("EUR/USD", "sell", None, 1.0751)
    assert args[4] == [("TP1", 1.0569), ("TP2", 1.0460), ("TP3", 1.0315)]
    assert kwargs["risk_perc"] == 1.0 and kwargs["check_duplicates"] is True


def test_split_button_without_tp3_sends_two_targets(tmp_path):
    mt5 = FakeMT5(split_results=THREE[:2])
    n = make_notifier(mt5, sig={**SIG, "tp3": 0.0})

    press(n, "mt5_open_split:h1", tmp_path)

    assert mt5.split_calls[0][0][4] == [("TP1", 1.0569), ("TP2", 1.0460)]


def test_split_button_tracks_only_runner_legs_without_partial_close(tmp_path):
    mt5 = FakeMT5(split_results=THREE)
    n = make_notifier(mt5)

    press(n, "mt5_open_split:h1", tmp_path)

    tracked = [t["args"][0] for t in n.db.trades]
    assert tracked == [12, 13], "TP1 leg o'zi TP1 da yopiladi: kuzatuvga yozilmaydi"
    assert all(t["no_partial"] for t in n.db.trades)
    assert all(t["login"] == 1001 for t in n.db.trades)
    assert n.db.trades[0]["args"][5] == 1.0569  # tp1 (BE darajasi)


def test_split_single_leg_is_a_normal_tracked_trade(tmp_path):
    mt5 = FakeMT5(split_results=[leg("TP2", 21, 1.0460, volume=0.01, count=1)])
    n = make_notifier(mt5)

    press(n, "mt5_open_split:h1", tmp_path)

    assert [t["no_partial"] for t in n.db.trades] == [False]


def test_split_button_on_inactive_account_is_not_tracked(tmp_path):
    mt5 = FakeMT5(split_results=[leg("TP2", 31, 1.0460, active=False)])
    n = make_notifier(mt5)

    press(n, "mt5_open_split:h1", tmp_path)

    assert n.db.trades == []
    assert "faqat faol hisob" in n.sent[-1]


def test_split_button_reports_every_leg_and_refusals(tmp_path):
    results = THREE[:2] + [{"ok": False, "tp_label": "TP3", "error": "Risk limiti", "login": 1001}]
    n = make_notifier(FakeMT5(split_results=results))

    press(n, "mt5_open_split:h1", tmp_path)

    text = n.sent[-1]
    assert "TP1" in text and "TP2" in text and "TP3" in text
    assert "#11" in text and "#12" in text and "Risk limiti" in text


def test_split_button_with_expired_signal_calls_nothing(tmp_path):
    mt5 = FakeMT5(split_results=THREE)
    n = make_notifier(mt5)
    n.pending_trade_signals.clear()

    press(n, "mt5_open_split:h1", tmp_path)

    assert mt5.split_calls == []
    assert "eskirgan" in n.sent[-1]


def test_split_button_ignores_non_admins(tmp_path):
    mt5 = FakeMT5(split_results=THREE)
    n = make_notifier(mt5, is_admin=False)

    press(n, "mt5_open_split:h1", tmp_path)

    assert mt5.split_calls == []


def test_split_button_with_fixed_lot_passes_lot_not_risk(tmp_path):
    mt5 = FakeMT5(split_results=THREE)
    n = make_notifier(mt5, sig={**SIG, "fixed_lot": True, "lot": 0.03})

    press(n, "mt5_open_split:h1", tmp_path)

    (args, kwargs), = mt5.split_calls
    assert args[2] == 0.03 and kwargs["risk_perc"] is None


# ── TP1 / TP2 / TP3 alohida tugmalar ──────────────────────────────────────────

@pytest.mark.parametrize("number, expected_tp", [(1, 1.0569), (2, 1.0460), (3, 1.0315)])
def test_single_tp_button_uses_that_target(tmp_path, number, expected_tp):
    ok = {"ok": True, "ticket": 41, "volume": 0.018, "price": 1.0674, "login": 1001, "is_active": True}
    mt5 = FakeMT5(single_results=[ok])
    n = make_notifier(mt5)

    press(n, f"mt5_open_tp:h1:{number}", tmp_path)

    (args, kwargs), = mt5.single_calls
    assert args == ("EUR/USD", "sell", None, 1.0751, expected_tp)
    assert kwargs["risk_perc"] == 1.0 and kwargs["check_duplicates"] is True
    assert f"TP{number}" in kwargs["comment"]
    assert n.db.trades[0]["args"][:2] == (41, "EUR/USD")
    assert n.db.trades[0]["args"][6] == expected_tp
    assert "#41" in n.sent[-1]


def test_single_tp_button_without_that_target_opens_nothing(tmp_path):
    mt5 = FakeMT5(single_results=[])
    n = make_notifier(mt5, sig={**SIG, "tp3": 0.0})

    press(n, "mt5_open_tp:h1:3", tmp_path)

    assert mt5.single_calls == []
    assert "TP3" in n.sent[-1]


@pytest.mark.parametrize("data", ["mt5_open_tp:h1:9", "mt5_open_tp:h1:x", "mt5_open_tp:h1"])
def test_single_tp_button_with_bad_number_opens_nothing(tmp_path, data):
    mt5 = FakeMT5()
    n = make_notifier(mt5)

    press(n, data, tmp_path)

    assert mt5.single_calls == []


def test_single_tp_button_with_expired_signal_calls_nothing(tmp_path):
    mt5 = FakeMT5()
    n = make_notifier(mt5)
    n.pending_trade_signals.clear()

    press(n, "mt5_open_tp:h1:2", tmp_path)

    assert mt5.single_calls == [] and "eskirgan" in n.sent[-1]
