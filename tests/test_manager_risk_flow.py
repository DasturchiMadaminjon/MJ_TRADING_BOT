"""core/manager.py: avto-savdo har doim risk foizi bilan (0.01 zaxira lotsiz),
Auto-Copy yoqilgan HAR hisobga alohida ochiladi, natija hisob bo'yicha ko'rsatiladi,
takroriy tekshiruv har hisobda (MT5Client ichida) bajariladi.
"""

import asyncio
from datetime import datetime
from types import SimpleNamespace as NS

import pytest

from core import manager as mgr_mod

CFG = {"trend": {"risk_perc": 2.0}, "smc": {"min_quality": 75.0}}
SIG = NS(
    direction="buy",
    entry=1.1002,
    sl=1.0982,
    tp1=1.1022,
    tp2=1.1042,
    tp3=1.1062,
    quality=90.0,
    reason="SMC",
    timestamp=datetime(2026, 12, 9, 10, 0),
)
CANT_FIT = "minimal lot (0.01) ham sig'maydi"


class FakeDB:
    def __init__(self, **settings):
        self.settings = settings
        self.trades = []

    def get_setting(self, key, default=""):
        return self.settings.get(key, default)

    def add_signal(self, *args, **kwargs):
        return None

    def add_mt5_trade(self, *args):
        self.trades.append(args)


class FakeNotifier:
    def __init__(self):
        self.sent = []
        self.pending_trade_signals = {}

    async def send(self, text, cid=None, kb=None):
        self.sent.append(text)
        return True

    async def send_photo(self, photo, caption="", cid=None, kb=None):
        self.sent.append(caption)
        return True


class FakeMT5:
    """open_trade YO'Q: manager faqat open_trade_all_accounts ni chaqirishi kerak."""

    def __init__(self, lot=0.06, why="OK", open_result=None, results=None):
        self.lot, self.why = lot, why
        ok = open_result or {
            "ok": True,
            "ticket": 7,
            "price": 1.1002,
            "volume": 0.06,
        }
        self.results = results or [
            {"login": 1001, "server": "S", "is_active": True, **ok}
        ]
        self.open_calls = []

    def get_account_info(self):
        return {"connected": True, "login": 1001, "balance": 600.0, "equity": 600.0}

    def calculate_lot(self, sym, entry, sl, risk):
        return self.lot

    def calculate_lot_ex(self, sym, entry, sl, risk):
        return self.lot, self.why

    def open_trade_all_accounts(self, *args, **kwargs):
        self.open_calls.append((args, kwargs))
        return self.results


def run(monkeypatch, mt5, auto="ON", streak=0, quality=90.0, **settings):
    # Bu fayl bitta-TP oqimini tekshiradi; TP-split (3 leg) tests/test_tp_split.py da.
    settings.setdefault("mt5_tp_split", "OFF")
    db = FakeDB(mt5_auto_trade=auto, **settings)
    notifier = FakeNotifier()
    monkeypatch.setattr(mgr_mod, "MT5Client", lambda _db: mt5)
    manager = mgr_mod.TradeManager(CFG, db, notifier)
    manager.loss_streak = streak
    sig = NS(**{**vars(SIG), "quality": quality})
    asyncio.run(manager.process_and_send_signal("EUR/USD", sig, {}))
    return manager, db, notifier


# ── avto-savdo: lot har doim risk foizidan, 0.01 zaxirasiz ───────────────────
def test_auto_trade_passes_risk_not_a_fallback_lot(monkeypatch):
    mt5 = FakeMT5(lot=None, why=CANT_FIT)
    run(monkeypatch, mt5)
    ((args, kwargs),) = mt5.open_calls
    assert args[2] is None  # 0.01 zaxira lot YO'Q
    assert kwargs["risk_perc"] == pytest.approx(2.0)
    assert kwargs["check_duplicates"] is True  # takroriy tekshiruv har hisobda


def test_auto_trade_risk_is_reduced_after_loss_streak(monkeypatch):
    mt5 = FakeMT5()
    run(monkeypatch, mt5, streak=3)
    assert mt5.open_calls[0][1]["risk_perc"] == pytest.approx(1.0)


def test_refusal_reason_reaches_telegram(monkeypatch):
    mt5 = FakeMT5(open_result={"ok": False, "error": "Lot hisoblanmadi: X"})
    _, db, notifier = run(monkeypatch, mt5)
    text = "\n".join(notifier.sent)
    assert "Avto-savdo ochilmadi" in text and "Lot hisoblanmadi: X" in text
    assert db.trades == []


def test_successful_auto_trade_is_recorded(monkeypatch):
    mt5 = FakeMT5()
    _, db, notifier = run(monkeypatch, mt5)
    assert len(db.trades) == 1
    assert "AVTO-SAVDO OCHILDI" in "\n".join(notifier.sent)


# ── lot sig'masa, signal xabarida sabab ko'rinadi ────────────────────────────
def test_signal_message_explains_why_no_lot(monkeypatch):
    mt5 = FakeMT5(lot=None, why=CANT_FIT)
    _, _, notifier = run(monkeypatch, mt5, auto="OFF")
    text = "\n".join(notifier.sent)
    assert "MT5 da savdo ochilmaydi" in text and CANT_FIT in text


def test_pending_signal_carries_risk_for_per_account_sizing(monkeypatch):
    mt5 = FakeMT5(lot=None, why=CANT_FIT)
    manager, _, notifier = run(monkeypatch, mt5, auto="OFF")
    (sig_data,) = notifier.pending_trade_signals.values()
    assert sig_data["risk_pct"] == pytest.approx(2.0)
    assert mt5.open_calls == []


# ── ikki hisob: har biriga alohida, natija hisob bo'yicha ─────────────────────
TWO_OK = [
    {
        "login": 1001,
        "server": "S",
        "is_active": True,
        "ok": True,
        "ticket": 7,
        "price": 1.1002,
        "volume": 0.06,
    },
    {
        "login": 1002,
        "server": "S",
        "is_active": False,
        "ok": True,
        "ticket": 8,
        "price": 1.1002,
        "volume": 0.01,
    },
]


def test_each_account_result_is_reported_separately(monkeypatch):
    results = [
        TWO_OK[0],
        {
            "login": 1002,
            "server": "S",
            "is_active": False,
            "ok": False,
            "error": "Lot hisoblanmadi: X",
        },
    ]
    mt5 = FakeMT5(results=results)
    _, db, notifier = run(monkeypatch, mt5)
    text = "\n".join(notifier.sent)
    assert "hisob 1001" in text and "AVTO-SAVDO OCHILDI" in text
    assert "hisob 1002" in text and "Avto-savdo ochilmadi" in text
    assert "Lot hisoblanmadi: X" in text
    assert len(db.trades) == 1


def test_single_account_message_has_no_account_tag(monkeypatch):
    _, _, notifier = run(monkeypatch, FakeMT5())
    assert "hisob 1001" not in "\n".join(notifier.sent)


def test_only_active_account_trade_is_tracked_for_breakeven(monkeypatch):
    mt5 = FakeMT5(results=TWO_OK)
    _, db, notifier = run(monkeypatch, mt5)
    assert [t[0] for t in db.trades] == [7]  # faqat faol hisob (#7)
    assert "faqat faol hisob" in "\n".join(notifier.sent)


def test_no_tracking_hint_when_only_active_account_traded(monkeypatch):
    _, _, notifier = run(monkeypatch, FakeMT5())
    assert "faqat faol hisob" not in "\n".join(notifier.sent)


# ── avto-savdo shartlari o'zgarmagan ─────────────────────────────────────────
def test_auto_off_never_opens(monkeypatch):
    mt5 = FakeMT5()
    run(monkeypatch, mt5, auto="OFF")
    assert mt5.open_calls == []


def test_low_quality_never_opens(monkeypatch):
    mt5 = FakeMT5()
    run(monkeypatch, mt5, quality=50.0)
    assert mt5.open_calls == []
