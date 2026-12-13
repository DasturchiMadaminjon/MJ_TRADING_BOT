"""D2 rejasi: pozitsiya limiti, haftalik/umumiy drawdown, soya jurnali, dashboard.

unittest bilan yoziladi (``python -m unittest discover -s tests``); pytest ham ishlatadi.
Hamma narsa o'zida: MetaTrader5 o'rniga soxta modul, DB uchun vaqtinchalik fayl.
Loyiha ildizidan ishga tushiring.
"""

import asyncio
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils import mt5_client as mc  # noqa: E402
from utils import risk_guard, risk_settings  # noqa: E402
from utils.database import DatabaseManager  # noqa: E402
from utils import shadow_journal as sj  # noqa: E402
from utils import chart_store, dashboard  # noqa: E402

try:  # bot.py loyiha ildizidagi hamma modullarni talab qiladi (to'liq loyihada bor)
    from bot import GeminiBot  # noqa: E402
except Exception:  # pragma: no cover - faqat to'liq bo'lmagan nusxada
    GeminiBot = None

SL, TP = 1.0982, 1.1042  # EURUSD BUY @1.1002, SL masofa = 20 pip


# ── umumiy yordamchilar ───────────────────────────────────────────────────────
class TempDirCase(unittest.TestCase):
    """Har test uchun vaqtinchalik papka (tugagach o'chiriladi)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = self._tmp.name

    def path(self, name):
        return os.path.join(self.tmp, name)


class DictDB:
    """get_setting/set_setting beradigan eng oddiy DB."""

    def __init__(self, **data):
        self.data = {k: str(v) for k, v in data.items()}

    def get_setting(self, key, default=""):
        return self.data.get(key, default)

    def set_setting(self, key, value):
        self.data[key] = str(value)


def deal(profit, when=None, type_=1, entry=1, pid=1):
    """MT5 deal: type 1 = SELL, entry 1 = OUT (yopuvchi), 2 = balans (depozit)."""
    return NS(
        type=type_,
        entry=entry,
        profit=profit,
        position_id=pid,
        time=int(when if when is not None else datetime.now(timezone.utc).timestamp()),
        commission=0.0,
        swap=0.0,
        fee=0.0,
    )


def position(side=0, ticket=500, symbol="EURUSD"):
    return NS(
        ticket=ticket,
        symbol=symbol,
        type=side,
        volume=0.01,
        price_open=1.1,
        price_current=1.1,
        sl=1.09,
        tp=1.12,
        profit=0.0,
        magic=272026,
        comment="",
    )


class FakeMT5:
    """MetaTrader5 o'rniga: bitta EURUSD, har hisobga alohida balans/equity."""

    ORDER_FILLING_FOK = 0
    ORDER_FILLING_IOC = 1
    ORDER_FILLING_RETURN = 2
    ORDER_TYPE_BUY = 0
    ORDER_TYPE_SELL = 1
    ORDER_TIME_GTC = 0
    TRADE_ACTION_DEAL = 1
    TRADE_RETCODE_DONE = 10009
    POSITION_TYPE_BUY = 0

    def __init__(self, balances):
        self.accounts = {
            login: NS(
                login=login,
                server="S",
                name="n",
                company="c",
                currency="USD",
                leverage=500,
                trade_mode=2,
                balance=bal,
                equity=bal,
                margin=0.0,
                margin_free=bal,
                margin_level=0.0,
                profit=0.0,
            )
            for login, bal in balances.items()
        }
        self.current = next(iter(balances))
        self.deals = {}
        self.positions = {}
        self.orders = []

    def initialize(self, *args, **kw):
        if kw.get("login") in self.accounts:
            self.current = kw["login"]
        return True

    def shutdown(self):
        return True

    def login(self, login, password=None, server=None):
        if login not in self.accounts:
            return False
        self.current = login
        return True

    def last_error(self):
        return (1, "fake")

    def account_info(self):
        return self.accounts[self.current]

    def symbol_info(self, name):
        if name != "EURUSD":
            return None
        return NS(
            name="EURUSD",
            digits=5,
            spread=10,
            point=0.00001,
            trade_tick_size=0.00001,
            trade_tick_value=1.0,
            volume_min=0.01,
            volume_max=100.0,
            volume_step=0.01,
            filling_mode=1,
        )

    def symbol_select(self, name, flag):
        return True

    def symbols_get(self):
        return []

    def symbol_info_tick(self, name):
        return NS(ask=1.1002, bid=1.1000)

    def history_deals_get(self, a, b):
        return self.deals.get(self.current, [])

    def positions_get(self, ticket=None):
        return self.positions.get(self.current, [])

    def order_send(self, req):
        self.orders.append((self.current, req))
        return NS(
            retcode=self.TRADE_RETCODE_DONE,
            order=1000 + len(self.orders),
            price=req["price"],
            comment="ok",
        )


class MT5Case(TempDirCase):
    """MT5Client + haqiqiy DatabaseManager + soxta MetaTrader5."""

    def make_client(self, balances=None, logins=None, **settings):
        balances = balances or {1001: 600.0}
        self.fake = FakeMT5(balances)
        for patcher in (
            mock.patch.object(mc, "mt5", self.fake),
            mock.patch.object(mc, "MT5_AVAILABLE", True),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.db = DatabaseManager(self.path("t.db"))
        client = mc.MT5Client(self.db)
        for i, login in enumerate(logins or list(balances)):
            client.add_or_update_account(login, "pw", "S", set_active=(i == 0))
        for key, value in settings.items():
            self.db.set_setting(key, str(value))
        return client


# ═════════════════════════════════════════════════════════════════════════════
# 1. Instrument bo'yicha pozitsiya limiti
# ═════════════════════════════════════════════════════════════════════════════
class PositionLimitSettingTests(unittest.TestCase):
    def test_alias_is_registered_with_default_one(self):
        key, default, _desc, lo, hi, zero_ok = risk_settings.KEYS["max_pos_per_symbol"]
        self.assertEqual(key, "mt5_max_pos_per_symbol")
        self.assertEqual(default, "1")
        self.assertEqual((lo, hi, zero_ok), (0, 20, True))

    def test_valid_integers_are_stored_without_decimal_point(self):
        for raw, stored in (
            ("0", "0"),
            ("1", "1"),
            (2, "2"),
            ("3", "3"),
            ("20", "20"),
            ("2.0", "2"),
        ):
            db = DictDB()
            ok, _msg = risk_settings.set_value(db, "max_pos_per_symbol", raw)
            self.assertTrue(ok, raw)
            self.assertEqual(db.data["mt5_max_pos_per_symbol"], stored)

    def test_out_of_range_fractions_and_garbage_are_rejected(self):
        for raw in ("21", "-1", "1.5", "abc", "nan", "inf", "", None):
            db = DictDB()
            ok, _msg = risk_settings.set_value(db, "max_pos_per_symbol", raw)
            self.assertFalse(ok, repr(raw))
            self.assertNotIn("mt5_max_pos_per_symbol", db.data)

    def test_get_all_and_render_include_the_limit(self):
        db = DictDB(mt5_max_pos_per_symbol="3")
        self.assertEqual(risk_settings.get_all(db)["max_pos_per_symbol"], "3")
        self.assertIn("max_pos_per_symbol", risk_settings.render(db))
        self.assertEqual(risk_settings.get_all(DictDB())["max_pos_per_symbol"], "1")


class DuplicateGuardTests(MT5Case):
    def open(self, client, **kw):
        return client.open_trade_all_accounts(
            "EUR/USD", "buy", None, SL, TP, risk_perc=2.0, **kw
        )

    def test_limit_one_blocks_second_same_side_entry(self):
        client = self.make_client(mt5_max_pos_per_symbol="1")
        self.fake.positions[1001] = [position()]
        res = self.open(client, check_duplicates=True)[0]
        self.assertFalse(res["ok"])
        self.assertIn("takroriy", res["error"])
        self.assertEqual(self.fake.orders, [])

    def test_limit_two_allows_one_open_but_blocks_two(self):
        client = self.make_client(mt5_max_pos_per_symbol="2")
        self.fake.positions[1001] = [position()]
        self.assertTrue(self.open(client, check_duplicates=True)[0]["ok"])
        self.fake.positions[1001] = [position(ticket=1), position(ticket=2)]
        self.assertFalse(self.open(client, check_duplicates=True)[0]["ok"])

    def test_zero_means_unlimited(self):
        # umumiy ochiq risk himoyasi alohida mavzu: bu yerda o'chiriladi
        client = self.make_client(mt5_max_pos_per_symbol="0", mt5_max_open_risk_pct="0")
        self.fake.positions[1001] = [position(ticket=i) for i in range(5)]
        self.assertTrue(self.open(client, check_duplicates=True)[0]["ok"])

    def test_other_side_and_other_symbol_do_not_count(self):
        client = self.make_client(mt5_max_pos_per_symbol="1")
        self.fake.positions[1001] = [
            position(side=1),
            position(symbol="USDCAD", ticket=7),
        ]
        self.assertTrue(self.open(client, check_duplicates=True)[0]["ok"])

    def test_flag_is_off_by_default_for_backward_compatibility(self):
        client = self.make_client(mt5_max_pos_per_symbol="1")
        self.fake.positions[1001] = [position()]
        self.assertTrue(self.open(client)[0]["ok"])

    def test_limit_is_checked_for_each_account_separately(self):
        client = self.make_client(
            {1001: 600.0, 1002: 600.0}, mt5_max_pos_per_symbol="1"
        )
        self.fake.positions[1001] = [position()]
        by_login = {r["login"]: r for r in self.open(client, check_duplicates=True)}
        self.assertFalse(by_login[1001]["ok"])
        self.assertTrue(by_login[1002]["ok"])


class FakeMt5Facade:
    """TelegramNotifier ko'radigan MT5Client qismi."""

    def __init__(self, results=None):
        self.calls = []
        self.results = results or []
        self.alerts = []

    def get_account_info(self):
        return {"connected": False}

    def list_accounts(self):
        return []

    def get_open_positions(self):
        return []

    def open_trade_all_accounts(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.results

    def drain_alerts(self):
        out, self.alerts = self.alerts, []
        return out


class FakeSession:
    async def post(self, *args, **kwargs):
        return None


class TelegramCase(TempDirCase):
    ADMIN = "111"

    def make_notifier(self, mt5=None):
        from utils import telegram as tg

        n = object.__new__(tg.TelegramNotifier)
        n.admins = [self.ADMIN]
        n.db = DatabaseManager(self.path("tg.db"))
        n.mt5 = mt5 or FakeMt5Facade()
        n.user_states, n.temp_data, n.pending_trade_signals = {}, {}, {}
        n.base, n.proxy = "https://api.telegram.org/botTEST", None
        n.chat_history, n.MAX_HISTORY = {}, 5
        n.onboarding_done, n.price_alerts = set(), {}
        n.sent = []

        async def send(text, cid=None, kb=None):
            n.sent.append(
                {"text": text, "cid": cid, "kb": json.loads(kb) if kb else None}
            )

        n.send = send
        return n

    def call(self, n, update, who=None):
        update = dict(update, update_id=1)
        asyncio.run(
            n.handle_update(
                update,
                {},
                {"symbols": ["EUR/USD"]},
                FakeSession(),
                self.path("off.txt"),
            )
        )

    def press(self, n, data, who=None):
        uid = who or self.ADMIN
        self.call(
            n,
            {
                "callback_query": {
                    "id": "c1",
                    "data": data,
                    "from": {"id": int(uid)},
                    "message": {"chat": {"id": int(uid)}},
                }
            },
        )

    def type(self, n, text, who=None):
        uid = who or self.ADMIN
        self.call(
            n,
            {
                "message": {
                    "text": text,
                    "from": {"id": int(uid)},
                    "chat": {"id": int(uid)},
                }
            },
        )


class TelegramPositionLimitTests(TelegramCase):
    def test_label_and_keyboard_helpers(self):
        from utils import telegram as tg

        self.assertEqual(tg.TelegramNotifier.pos_limit_label("1"), "1 ta")
        self.assertEqual(tg.TelegramNotifier.pos_limit_label("3"), "3 ta")
        self.assertEqual(tg.TelegramNotifier.pos_limit_label("0"), "Cheklovsiz")
        self.assertEqual(tg.TelegramNotifier.pos_limit_label("2.0"), "2 ta")
        self.assertEqual(
            tg.TelegramNotifier.pos_limit_label("zzz"), "1 ta"
        )  # buzuq qiymat: standart
        rows = tg.TelegramNotifier.pos_limit_keyboard("2")["inline_keyboard"]
        buttons = [b for row in rows for b in row]
        self.assertEqual(
            [b["callback_data"] for b in buttons],
            ["mt5_poslim:1", "mt5_poslim:2", "mt5_poslim:3", "mt5_poslim:0"],
        )
        self.assertTrue(
            any(b["text"].startswith("✅") and "2" in b["text"] for b in buttons)
        )
        self.assertIn("Cheklovsiz", buttons[-1]["text"])

    def test_mt5_menu_shows_the_instrument_limit_button(self):
        n = self.make_notifier()
        n.db.set_setting("mt5_max_pos_per_symbol", "3")
        asyncio.run(n._send_mt5_menu(self.ADMIN))
        keyboard = n.sent[0]["kb"]["keyboard"]
        texts = [b["text"] for row in keyboard for b in row]
        self.assertIn("📊 Instrument limiti: 3 ta", texts)

    def test_default_button_text_when_nothing_saved_and_when_unlimited(self):
        n = self.make_notifier()
        asyncio.run(n._send_mt5_menu(self.ADMIN))
        texts = [b["text"] for row in n.sent[0]["kb"]["keyboard"] for b in row]
        self.assertIn("📊 Instrument limiti: 1 ta", texts)
        n.db.set_setting("mt5_max_pos_per_symbol", "0")
        asyncio.run(n._send_mt5_menu(self.ADMIN))
        texts = [b["text"] for row in n.sent[-2]["kb"]["keyboard"] for b in row]
        self.assertIn("📊 Instrument limiti: Cheklovsiz", texts)

    def test_pressing_the_button_offers_1_2_3_and_unlimited(self):
        n = self.make_notifier()
        self.type(n, "📊 Instrument limiti: 1 ta")
        offered = [
            b["callback_data"]
            for m in n.sent
            if m["kb"] and "inline_keyboard" in m["kb"]
            for row in m["kb"]["inline_keyboard"]
            for b in row
        ]
        self.assertEqual(
            offered, ["mt5_poslim:1", "mt5_poslim:2", "mt5_poslim:3", "mt5_poslim:0"]
        )

    def test_choosing_a_value_saves_it_to_sqlite(self):
        n = self.make_notifier()
        for value in ("2", "3", "0", "1"):
            self.press(n, f"mt5_poslim:{value}")
            self.assertEqual(n.db.get_setting("mt5_max_pos_per_symbol", "?"), value)
        # saqlangan qiymat yangi DatabaseManager orqali ham o'qiladi (SQLite'da)
        self.assertEqual(
            DatabaseManager(self.path("tg.db")).get_setting("mt5_max_pos_per_symbol"),
            "1",
        )

    def test_non_admin_cannot_change_the_limit(self):
        n = self.make_notifier()
        self.press(n, "mt5_poslim:3", who="222")
        self.assertEqual(n.db.get_setting("mt5_max_pos_per_symbol", "yo'q"), "yo'q")

    def test_forged_values_are_rejected(self):
        n = self.make_notifier()
        for bad in ("99", "-1", "abc", "1.5", "1;DROP TABLE stats"):
            self.press(n, f"mt5_poslim:{bad}")
        self.assertEqual(n.db.get_setting("mt5_max_pos_per_symbol", "yo'q"), "yo'q")
        self.assertTrue(any("❌" in m["text"] for m in n.sent))

    def test_one_click_trade_checks_duplicates(self):
        facade = FakeMt5Facade(
            results=[
                {
                    "ok": True,
                    "login": 1,
                    "ticket": 5,
                    "volume": 0.01,
                    "price": 1.1,
                    "is_active": True,
                }
            ]
        )
        n = self.make_notifier(facade)
        n.pending_trade_signals["h1"] = {
            "symbol": "EUR/USD",
            "direction": "buy",
            "sl": 1.09,
            "tp1": 1.11,
            "tp2": 1.12,
            "lot": 0.01,
            "risk_pct": 2.0,
        }
        self.press(n, "mt5_open:h1")
        self.assertEqual(len(facade.calls), 1)
        self.assertIs(facade.calls[0][1].get("check_duplicates"), True)


# ═════════════════════════════════════════════════════════════════════════════
# 2. Haftalik zarar va umumiy drawdown kill-switch
# ═════════════════════════════════════════════════════════════════════════════
def utc(y, m, d, h=0, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=timezone.utc)


class WeekStartTests(unittest.TestCase):
    def test_midweek_goes_back_to_monday_midnight_utc(self):
        self.assertEqual(
            risk_guard.week_start_utc(utc(2026, 12, 9, 15, 30)), utc(2026, 12, 7)
        )

    def test_monday_midnight_is_its_own_week_start(self):
        self.assertEqual(risk_guard.week_start_utc(utc(2026, 12, 7)), utc(2026, 12, 7))

    def test_sunday_night_belongs_to_the_previous_monday(self):
        self.assertEqual(
            risk_guard.week_start_utc(utc(2026, 12, 13, 23, 59)), utc(2026, 12, 7)
        )

    def test_naive_datetime_is_taken_as_utc_and_other_zones_converted(self):
        self.assertEqual(
            risk_guard.week_start_utc(datetime(2026, 12, 9, 12)), utc(2026, 12, 7)
        )
        tashkent = timezone(timedelta(hours=5))
        # Dushanba 03:00 Toshkent = yakshanba 22:00 UTC: oldingi hafta
        self.assertEqual(
            risk_guard.week_start_utc(datetime(2026, 12, 7, 3, tzinfo=tashkent)),
            utc(2026, 11, 30),
        )


class WeeklyLossStatusTests(unittest.TestCase):
    def test_below_limit_is_allowed(self):
        ok, pct, why = risk_guard.weekly_loss_status(-50.0, 0.0, 1000.0, 6.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(pct, 5.0)
        self.assertEqual(why, "OK")

    def test_exactly_at_limit_blocks(self):
        ok, pct, why = risk_guard.weekly_loss_status(-60.0, 0.0, 1000.0, 6.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(pct, 6.0)
        self.assertIn("Haftalik", why)

    def test_above_limit_blocks_and_message_has_numbers(self):
        ok, pct, why = risk_guard.weekly_loss_status(-80.0, 0.0, 1000.0, 6.0)
        self.assertFalse(ok)
        self.assertIn("8.0", why)
        self.assertIn("6", why)

    def test_open_losses_add_to_closed_losses(self):
        ok, pct, _ = risk_guard.weekly_loss_status(-40.0, -25.0, 1000.0, 6.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(pct, 6.5)

    def test_open_profit_offsets_closed_loss(self):
        ok, pct, _ = risk_guard.weekly_loss_status(-70.0, 30.0, 1000.0, 6.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(pct, 4.0)

    def test_profit_week_has_zero_loss(self):
        ok, pct, _ = risk_guard.weekly_loss_status(120.0, 10.0, 1000.0, 6.0)
        self.assertTrue(ok)
        self.assertEqual(pct, 0.0)

    def test_zero_or_negative_limit_disables_the_check(self):
        for limit in (0, 0.0, -1):
            ok, pct, why = risk_guard.weekly_loss_status(-900.0, -50.0, 1000.0, limit)
            self.assertTrue(ok)
            self.assertEqual((pct, why), (0.0, "OK"))

    def test_missing_base_fails_closed(self):
        for base in (0, -5, float("nan")):
            ok, _pct, why = risk_guard.weekly_loss_status(-1.0, 0.0, base, 6.0)
            self.assertFalse(ok, base)
            self.assertIn("baza", why.lower())

    def test_garbage_numbers_fail_closed(self):
        ok, _pct, _why = risk_guard.weekly_loss_status(float("nan"), 0.0, 1000.0, 6.0)
        self.assertFalse(ok)


class TotalDrawdownStatusTests(unittest.TestCase):
    def test_new_high_raises_the_peak(self):
        ok, dd, peak, why = risk_guard.total_drawdown_status(1100.0, 1000.0, 12.0)
        self.assertTrue(ok)
        self.assertEqual((dd, peak, why), (0.0, 1100.0, "OK"))

    def test_peak_never_goes_down(self):
        ok, dd, peak, _ = risk_guard.total_drawdown_status(950.0, 1000.0, 12.0)
        self.assertTrue(ok)
        self.assertEqual(peak, 1000.0)
        self.assertAlmostEqual(dd, 5.0)

    def test_just_below_limit_is_allowed(self):
        ok, dd, _peak, _ = risk_guard.total_drawdown_status(880.5, 1000.0, 12.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(dd, 11.95)

    def test_exactly_at_limit_triggers_kill_switch(self):
        ok, dd, peak, why = risk_guard.total_drawdown_status(880.0, 1000.0, 12.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(dd, 12.0)
        self.assertEqual(peak, 1000.0)
        self.assertIn("drawdown", why.lower())

    def test_deeper_drawdown_triggers(self):
        ok, dd, _peak, why = risk_guard.total_drawdown_status(700.0, 1000.0, 12.0)
        self.assertFalse(ok)
        self.assertAlmostEqual(dd, 30.0)
        self.assertIn("30.0", why)

    def test_unknown_peak_starts_at_current_equity(self):
        for peak in (0, None, -3, "", "abc"):
            ok, dd, new_peak, _ = risk_guard.total_drawdown_status(500.0, peak, 12.0)
            self.assertTrue(ok, peak)
            self.assertEqual((dd, new_peak), (0.0, 500.0))

    def test_disabled_limit_still_reports_the_peak_but_never_blocks(self):
        ok, _dd, peak, why = risk_guard.total_drawdown_status(100.0, 1000.0, 0)
        self.assertTrue(ok)
        self.assertEqual((peak, why), (1000.0, "OK"))

    def test_zero_negative_or_garbage_equity_fails_closed(self):
        for equity in (0, -10, float("nan"), float("inf")):
            ok, _dd, _peak, _why = risk_guard.total_drawdown_status(equity, 1000.0, 12.0)
            self.assertFalse(ok, equity)


class FrozenClockMixin:
    """mt5_client dagi ``datetime.now`` ni qotiradi (hafta chegarasi testlari uchun)."""

    NOW = utc(2026, 12, 9, 12, 0)  # chorshanba

    def freeze(self, when):
        self.NOW = when
        outer = self

        class Frozen(datetime):
            @classmethod
            def now(cls, tz=None):
                return (
                    outer.NOW.astimezone(tz) if tz else outer.NOW.replace(tzinfo=None)
                )

        patcher = mock.patch.object(mc, "datetime", Frozen)
        patcher.start()
        self.addCleanup(patcher.stop)


class WeeklyBase(FrozenClockMixin, MT5Case):
    """Soxta soat (chorshanba 2026-12-09 12:00 UTC) + vaqt oynali deal tarixi."""

    MONDAY = utc(2026, 12, 7, 10).timestamp()
    LAST_FRIDAY = utc(2026, 12, 4, 10).timestamp()

    def setUp(self):
        super().setUp()
        self.freeze(utc(2026, 12, 9, 12, 0))
        # deallarni vaqt oynasi bo'yicha filtrlaydigan soxta tarix
        orig = FakeMT5.history_deals_get

        def windowed(fake, a, b):
            return [
                d for d in orig(fake, a, b) if a.timestamp() <= d.time <= b.timestamp()
            ]

        patcher = mock.patch.object(FakeMT5, "history_deals_get", windowed)
        patcher.start()
        self.addCleanup(patcher.stop)


class WeeklyKillSwitchTests(WeeklyBase):
    def trade(self, client):
        return client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    def test_week_loss_above_limit_blocks_with_clear_message(self):
        client = self.make_client()
        self.fake.deals[1001] = [deal(-40.0, self.MONDAY)]  # 40/640 = 6.25%
        res = self.trade(client)
        self.assertFalse(res["ok"])
        self.assertIn("Haftalik", res["error"])
        self.assertEqual(self.fake.orders, [])

    def test_week_loss_below_limit_is_allowed(self):
        client = self.make_client()
        self.fake.deals[1001] = [deal(-20.0, self.MONDAY)]  # 3.1%
        self.assertTrue(self.trade(client)["ok"])

    def test_previous_week_losses_are_ignored(self):
        client = self.make_client()
        self.fake.deals[1001] = [deal(-100.0, self.LAST_FRIDAY)]
        self.assertTrue(self.trade(client)["ok"])

    def test_deposits_are_not_losses(self):
        client = self.make_client()
        self.fake.deals[1001] = [deal(-500.0, self.MONDAY, type_=2, entry=0)]
        self.assertTrue(self.trade(client)["ok"])

    def test_open_floating_loss_counts_too(self):
        client = self.make_client(mt5_daily_dd_pct="50", mt5_daily_dd_precheck="0")
        self.fake.deals[1001] = [deal(-10.0, self.MONDAY)]
        self.fake.accounts[1001].profit = -30.0  # (10 + 30) / 610 = 6.56%
        res = self.trade(client)
        self.assertFalse(res["ok"])
        self.assertIn("Haftalik", res["error"])

    def test_limit_is_configurable_and_zero_disables(self):
        client = self.make_client(mt5_weekly_dd_pct="10")
        self.fake.deals[1001] = [deal(-40.0, self.MONDAY)]
        self.assertTrue(self.trade(client)["ok"])
        client.db.set_setting("mt5_weekly_dd_pct", "1")
        self.assertFalse(self.trade(client)["ok"])
        client.db.set_setting("mt5_weekly_dd_pct", "0")
        self.assertTrue(self.trade(client)["ok"])

    def test_admin_alert_is_sent_once_per_week(self):
        client = self.make_client()
        self.fake.deals[1001] = [deal(-40.0, self.MONDAY)]
        self.assertFalse(self.trade(client)["ok"])
        alerts = client.drain_alerts()
        self.assertEqual(len(alerts), 1)
        self.assertIn("Haftalik", alerts[0])
        self.assertFalse(self.trade(client)["ok"])  # xuddi shu hafta: yana xabar yo'q
        self.assertEqual(client.drain_alerts(), [])
        # keyingi hafta yana zarar bo'lsa, yana bitta xabar
        self.freeze(utc(2026, 12, 16, 12, 0))
        self.fake.deals[1001] = [deal(-40.0, utc(2026, 12, 14, 10).timestamp())]
        self.assertFalse(self.trade(client)["ok"])
        self.assertEqual(len(client.drain_alerts()), 1)

    def test_alert_text_has_no_secrets(self):
        client = self.make_client()
        self.db.set_setting("mt5_password", "supersecret")
        self.fake.deals[1001] = [deal(-40.0, self.MONDAY)]
        self.trade(client)
        self.assertNotIn("supersecret", " ".join(client.drain_alerts()))


class TotalKillSwitchTests(FrozenClockMixin, MT5Case):
    def setUp(self):
        super().setUp()
        self.freeze(utc(2026, 12, 9, 12, 0))

    def set_equity(self, value, login=1001):
        acc = self.fake.accounts[login]
        acc.balance = acc.equity = acc.margin_free = value

    def trade(self, client):
        return client.open_trade("EUR/USD", "buy", 0.01, SL, TP)

    def test_first_check_sets_the_peak_to_current_equity(self):
        client = self.make_client({1001: 600.0})
        self.assertTrue(self.trade(client)["ok"])
        self.assertEqual(float(self.db.get_setting("mt5_peak_equity_1001")), 600.0)

    def test_peak_only_rises(self):
        client = self.make_client({1001: 600.0})
        self.trade(client)
        self.set_equity(700.0)
        self.trade(client)
        self.assertEqual(float(self.db.get_setting("mt5_peak_equity_1001")), 700.0)
        self.set_equity(650.0)
        self.trade(client)
        self.assertEqual(float(self.db.get_setting("mt5_peak_equity_1001")), 700.0)

    def test_drawdown_at_limit_activates_kill_switch_and_alerts_once(self):
        client = self.make_client({1001: 700.0})
        self.trade(client)  # pik = 700
        placed = len(self.fake.orders)
        client.drain_alerts()
        self.set_equity(600.0)  # 14.3%
        res = self.trade(client)
        self.assertFalse(res["ok"])
        self.assertIn("drawdown", res["error"].lower())
        self.assertEqual(self.db.get_setting("mt5_kill_switch_1001"), "1")
        alerts = client.drain_alerts()
        self.assertEqual(len(alerts), 1)
        self.assertIn("KILL", alerts[0])
        self.assertIn("kill_reset", alerts[0])
        self.assertFalse(self.trade(client)["ok"])
        self.assertEqual(client.drain_alerts(), [])  # shu kun yana xabar yo'q
        self.assertEqual(
            len(self.fake.orders), placed
        )  # kill-switch davrida order ketmadi

    def test_kill_switch_stays_on_after_equity_recovers_until_reset(self):
        client = self.make_client({1001: 700.0})
        self.trade(client)
        self.set_equity(600.0)
        self.assertFalse(self.trade(client)["ok"])
        self.set_equity(699.0)  # deyarli tiklandi, lekin kill-switch yoniq
        res = self.trade(client)
        self.assertFalse(res["ok"])
        self.assertIn("kill_reset", res["error"])
        count = risk_settings.reset_kill_switch(self.db)
        self.assertGreaterEqual(count, 2)
        self.assertTrue(self.trade(client)["ok"])  # yangi pik = joriy equity
        self.assertEqual(float(self.db.get_setting("mt5_peak_equity_1001")), 699.0)

    def test_next_day_alert_is_sent_again_while_latched(self):
        client = self.make_client({1001: 700.0})
        self.trade(client)
        self.set_equity(600.0)
        self.trade(client)
        self.assertEqual(len(client.drain_alerts()), 1)
        self.freeze(utc(2026, 12, 10, 9, 0))
        self.assertFalse(self.trade(client)["ok"])
        self.assertEqual(len(client.drain_alerts()), 1)

    def test_zero_limit_disables_everything_including_a_latch(self):
        client = self.make_client({1001: 700.0})
        self.trade(client)
        self.set_equity(600.0)
        self.assertFalse(self.trade(client)["ok"])
        self.db.set_setting("mt5_total_dd_pct", "0")
        self.assertTrue(self.trade(client)["ok"])

    def test_each_account_has_its_own_peak_and_latch(self):
        client = self.make_client({1001: 700.0, 1002: 700.0})
        by_login = {
            r["login"]: r
            for r in client.open_trade_all_accounts("EUR/USD", "buy", 0.01, SL, TP)
        }
        self.assertTrue(by_login[1001]["ok"] and by_login[1002]["ok"])
        self.set_equity(600.0, login=1001)
        by_login = {
            r["login"]: r
            for r in client.open_trade_all_accounts("EUR/USD", "buy", 0.01, SL, TP)
        }
        self.assertFalse(by_login[1001]["ok"])
        self.assertTrue(by_login[1002]["ok"])

    def test_daily_and_weekly_guards_still_come_first(self):
        client = self.make_client({1001: 700.0})
        self.fake.deals[1001] = [
            deal(-30.0, utc(2026, 12, 9, 8).timestamp())
        ]  # bugun: 4.3% > 3%
        res = self.trade(client)
        self.assertFalse(res["ok"])
        self.assertIn("Kunlik", res["error"])


class KillSwitchResetTests(TempDirCase):
    def test_reset_removes_latch_peak_and_alert_marks_only(self):
        db = DatabaseManager(self.path("r.db"))
        for key in (
            "mt5_kill_switch_1",
            "mt5_peak_equity_1",
            "mt5_alert_total_1",
            "mt5_daily_dd_pct",
        ):
            db.set_setting(key, "x")
        self.assertEqual(risk_settings.reset_kill_switch(db), 3)
        self.assertEqual(db.get_setting("mt5_kill_switch_1", "yo'q"), "yo'q")
        self.assertEqual(db.get_setting("mt5_peak_equity_1", "yo'q"), "yo'q")
        self.assertEqual(
            db.get_setting("mt5_daily_dd_pct"), "x"
        )  # boshqa sozlamalar joyida

    def test_cli_kill_reset_command(self):
        db = DatabaseManager(self.path("c.db"))
        db.set_setting("mt5_kill_switch_5", "1")
        self.assertEqual(risk_settings.main(["kill_reset"], db), 0)
        self.assertEqual(db.get_setting("mt5_kill_switch_5", "yo'q"), "yo'q")

    def test_cli_accepts_the_new_aliases(self):
        db = DatabaseManager(self.path("a.db"))
        self.assertEqual(risk_settings.main(["weekly_dd", "5"], db), 0)
        self.assertEqual(risk_settings.main(["total_dd", "10"], db), 0)
        self.assertEqual(risk_settings.main(["max_pos_per_symbol", "2"], db), 0)
        self.assertEqual(db.get_setting("mt5_weekly_dd_pct"), "5.0")
        self.assertEqual(db.get_setting("mt5_total_dd_pct"), "10.0")
        self.assertEqual(db.get_setting("mt5_max_pos_per_symbol"), "2")


class TelegramKillSwitchAlertTests(TelegramCase):
    def test_flush_sends_every_queued_alert_to_admins_and_empties_the_queue(self):
        facade = FakeMt5Facade()
        facade.alerts = ["🚨 haftalik", "🚨 umumiy"]
        n = self.make_notifier(facade)
        asyncio.run(n._flush_risk_alerts())
        self.assertEqual([m["text"] for m in n.sent], ["🚨 haftalik", "🚨 umumiy"])
        self.assertTrue(
            all(m["cid"] is None for m in n.sent)
        )  # cid yo'q = hamma adminlarga
        asyncio.run(n._flush_risk_alerts())
        self.assertEqual(len(n.sent), 2)

    def test_flush_survives_a_failing_queue(self):
        facade = FakeMt5Facade()
        facade.drain_alerts = mock.Mock(side_effect=RuntimeError("boom"))
        n = self.make_notifier(facade)
        asyncio.run(n._flush_risk_alerts())  # istisno ko'tarilmasligi kerak
        self.assertEqual(n.sent, [])

    def test_one_click_trade_flushes_alerts_right_after_the_attempt(self):
        facade = FakeMt5Facade(
            results=[{"ok": False, "login": 1, "error": "Haftalik zarar limiti"}]
        )
        facade.alerts = ["🚨 KILL-SWITCH"]
        n = self.make_notifier(facade)
        n.pending_trade_signals["h1"] = {
            "symbol": "EUR/USD",
            "direction": "buy",
            "sl": 1.09,
            "tp1": 1.11,
            "tp2": 1.12,
            "lot": 0.01,
            "risk_pct": 2.0,
        }
        self.press(n, "mt5_open:h1")
        texts = [m["text"] for m in n.sent]
        self.assertIn("🚨 KILL-SWITCH", texts)
        self.assertTrue(any("Haftalik zarar limiti" in t for t in texts))


# ── 3-vazifa: soya (shadow) jurnali va R-birlik statistikasi ─────────────────
T0 = datetime(2026, 12, 9, 10, 0, 0, tzinfo=timezone.utc)


def candles(rows, start=T0):
    """[(high, low), ...] -> 15 daqiqalik DataFrame (UTC indeks)."""
    import pandas as pd

    idx = pd.date_range(start, periods=len(rows), freq="15min", tz="UTC")
    return pd.DataFrame(
        {
            "open": [(h + l) / 2 for h, l in rows],
            "high": [h for h, _ in rows],
            "low": [l for _, l in rows],
            "close": [(h + l) / 2 for h, l in rows],
        },
        index=idx,
    )


class ShadowCase(TempDirCase):
    def setUp(self):
        super().setUp()
        self.j = sj.ShadowJournal(self.path("shadow.db"))

    def add(self, verdict="APPROVE", **over):
        args = dict(
            symbol="EUR/USD",
            direction="buy",
            timeframe="15m",
            entry=1.1000,
            sl=1.0900,
            tp1=1.1200,
            tp2=1.1300,
            ai_verdict=verdict,
            quality_score=82.5,
            session="London killzone",
            now=T0,
        )
        args.update(over)
        return self.j.record_signal(**args)

    def row(self, sig_id):
        return self.j.get(sig_id)


class ShadowRecordingTests(ShadowCase):
    def test_approved_signal_is_stored_with_every_field(self):
        sid = self.add("APPROVE")
        r = self.row(sid)
        self.assertEqual(r["ai_verdict"], "APPROVE")
        self.assertEqual(r["status"], "OPEN")
        self.assertEqual(
            (r["symbol"], r["direction"], r["timeframe"]), ("EUR/USD", "BUY", "15m")
        )
        self.assertEqual(
            (r["entry"], r["sl"], r["tp1"], r["tp2"]), (1.1, 1.09, 1.12, 1.13)
        )
        self.assertEqual((r["quality_score"], r["session"]), (82.5, "London killzone"))
        self.assertEqual(r["timestamp_utc"], "2026-12-09 10:00:00")
        self.assertEqual(r["expected_entry"], 1.1)
        self.assertIsNone(r["actual_fill"])
        self.assertIsNone(r["slippage_pips"])
        self.assertIsNone(r["result_r"])

    def test_rejected_signal_is_stored_too(self):
        sid = self.add(
            "REJECT", direction="sell", entry=1.1, sl=1.11, tp1=1.08, tp2=None
        )
        r = self.row(sid)
        self.assertEqual(
            (r["ai_verdict"], r["direction"], r["status"]), ("REJECT", "SELL", "OPEN")
        )
        self.assertIsNone(r["tp2"])

    def test_journal_holds_approve_and_reject_side_by_side(self):
        self.add("APPROVE")
        self.add("REJECT", symbol="GBP/USD")
        verdicts = sorted(r["ai_verdict"] for r in self.j.open_signals())
        self.assertEqual(verdicts, ["APPROVE", "REJECT"])

    def test_unknown_verdict_is_refused(self):
        with self.assertRaises(ValueError):
            self.add("MAYBE")

    def test_bad_prices_and_directions_are_refused(self):
        bad = [
            dict(direction="hold"),
            dict(sl=1.1100),  # BUY uchun SL kirishdan yuqorida
            dict(tp1=1.0800),  # BUY uchun TP kirishdan pastda
            dict(entry=float("nan")),
            dict(entry=0.0),
            dict(sl=1.1000),  # SL == entry (R bo'linishi nolga)
            dict(symbol=""),
        ]
        for over in bad:
            with self.subTest(over=over), self.assertRaises(ValueError):
                self.add(**over)
        self.assertEqual(self.j.open_signals(), [])

    def test_same_setup_in_the_same_hour_is_stored_once(self):
        a = self.add("APPROVE", now=T0)
        b = self.add("APPROVE", now=T0 + timedelta(minutes=20))
        self.assertEqual(a, b)
        self.assertEqual(len(self.j.open_signals()), 1)
        c = self.add("APPROVE", now=T0 + timedelta(hours=2))  # boshqa soat: yangi yozuv
        self.assertNotEqual(a, c)

    def test_sql_injection_in_text_fields_is_inert(self):
        evil = "EURUSD'); DROP TABLE shadow_signals; --"
        sid = self.add("APPROVE", symbol=evil, session="x' OR '1'='1")
        r = self.row(sid)
        self.assertEqual(r["symbol"], evil)
        self.assertEqual(len(self.j.open_signals()), 1)  # jadval hamon bor

    def test_data_survives_reopening_the_database_file(self):
        self.add("APPROVE")
        again = sj.ShadowJournal(self.path("shadow.db"))
        self.assertEqual(len(again.open_signals()), 1)


class ComputeRTests(unittest.TestCase):
    def test_r_is_signed_distance_in_risk_units(self):
        self.assertEqual(sj.compute_r("BUY", 1.10, 1.09, 1.12), 2.0)
        self.assertEqual(sj.compute_r("SELL", 1.10, 1.11, 1.08), 2.0)
        self.assertEqual(sj.compute_r("BUY", 1.10, 1.09, 1.095), -0.5)

    def test_stop_loss_is_exactly_minus_one_r(self):
        self.assertEqual(sj.compute_r("BUY", 1.1, 1.09, 1.09), -1.0)
        self.assertEqual(sj.compute_r("SELL", 1.1, 1.11, 1.11), -1.0)
        self.assertEqual(sj.compute_r("BUY", 66012.5, 65100.3, 65100.3), -1.0)

    def test_breakeven_exit_is_zero(self):
        self.assertEqual(sj.compute_r("BUY", 1.1, 1.09, 1.1), 0.0)

    def test_zero_risk_distance_is_an_error(self):
        with self.assertRaises(ValueError):
            sj.compute_r("BUY", 1.1, 1.1, 1.2)


class PipAndSlippageTests(ShadowCase):
    def test_pip_sizes_by_instrument(self):
        self.assertAlmostEqual(sj.pip_size("EUR/USD"), 0.0001)
        self.assertAlmostEqual(sj.pip_size("EURUSDm"), 0.0001)
        self.assertAlmostEqual(sj.pip_size("USD/JPY"), 0.01)
        self.assertAlmostEqual(sj.pip_size("XAU/USD"), 0.1)
        self.assertAlmostEqual(sj.pip_size("BTC/USDT"), 1.0)

    def test_buy_filled_higher_is_positive_slippage(self):
        sid = self.add("APPROVE")
        row = self.j.record_fill(
            "EURUSD", "buy", 1.10015, now=T0 + timedelta(minutes=1)
        )
        self.assertEqual(row["id"], sid)
        r = self.row(sid)
        self.assertAlmostEqual(r["actual_fill"], 1.10015)
        self.assertAlmostEqual(r["slippage_pips"], 1.5, places=6)
        self.assertEqual(r["expected_entry"], 1.1)

    def test_sell_filled_higher_is_negative_slippage_in_our_favour(self):
        sid = self.add("APPROVE", direction="sell", entry=1.1, sl=1.11, tp1=1.08)
        self.j.record_fill("EUR/USD", "sell", 1.10020, now=T0 + timedelta(minutes=1))
        self.assertAlmostEqual(self.row(sid)["slippage_pips"], -2.0, places=6)

    def test_broker_suffix_and_crypto_names_match(self):
        a = self.add(
            "APPROVE",
            symbol="BTC/USDT",
            entry=66000.0,
            sl=65000.0,
            tp1=68000.0,
            tp2=None,
        )
        got = self.j.record_fill(
            "BTCUSD", "buy", 66003.0, now=T0 + timedelta(minutes=1)
        )
        self.assertEqual(got["id"], a)
        self.assertAlmostEqual(self.row(a)["slippage_pips"], 3.0, places=6)

    def test_only_the_first_fill_is_recorded(self):
        sid = self.add("APPROVE")
        self.j.record_fill("EURUSD", "buy", 1.10010, now=T0 + timedelta(minutes=1))
        again = self.j.record_fill(
            "EURUSD", "buy", 1.10090, now=T0 + timedelta(minutes=2)
        )
        self.assertIsNone(again)
        self.assertAlmostEqual(self.row(sid)["actual_fill"], 1.1001)

    def test_other_symbol_direction_or_stale_signal_is_not_touched(self):
        sid = self.add("APPROVE")
        self.assertIsNone(self.j.record_fill("GBPUSD", "buy", 1.1, now=T0))
        self.assertIsNone(self.j.record_fill("EURUSD", "sell", 1.1, now=T0))
        self.assertIsNone(
            self.j.record_fill("EURUSD", "buy", 1.1, now=T0 + timedelta(hours=7))
        )
        self.assertIsNone(self.row(sid)["actual_fill"])

    def test_rejected_signals_never_get_a_fill(self):
        sid = self.add("REJECT")
        self.assertIsNone(self.j.record_fill("EURUSD", "buy", 1.1, now=T0))
        self.assertIsNone(self.row(sid)["actual_fill"])

    def test_garbage_fill_price_is_ignored(self):
        self.add("APPROVE")
        for bad in (None, 0, -1, float("nan"), "abc"):
            self.assertIsNone(self.j.record_fill("EURUSD", "buy", bad, now=T0))


class ShadowSettleTests(ShadowCase):
    """Virtual natija: sham high/low bo'yicha (utils/outcome.py)."""

    def test_tp1_touch_is_a_win_worth_the_rr(self):
        sid = self.add()
        status = self.j.settle(
            self.row(sid),
            candles([(1.105, 1.099), (1.121, 1.110)]),
            now=T0 + timedelta(hours=1),
        )
        r = self.row(sid)
        self.assertEqual(status, "WIN")
        self.assertEqual((r["status"], r["result_r"]), ("WIN", 2.0))
        self.assertEqual(r["exit_price"], 1.12)

    def test_stop_touch_is_a_loss_of_exactly_one_r(self):
        sid = self.add()
        status = self.j.settle(
            self.row(sid), candles([(1.101, 1.0895)]), now=T0 + timedelta(hours=1)
        )
        r = self.row(sid)
        self.assertEqual((status, r["status"], r["result_r"]), ("LOSS", "LOSS", -1.0))

    def test_sell_signal_win_and_loss(self):
        w = self.add(direction="sell", entry=1.1, sl=1.11, tp1=1.085, tp2=None)
        self.j.settle(self.row(w), candles([(1.102, 1.084)]), now=T0)
        self.assertEqual(self.row(w)["result_r"], 1.5)
        lose = self.add(
            direction="sell", entry=1.2, sl=1.21, tp1=1.18, tp2=None, symbol="GBP/USD"
        )
        self.j.settle(self.row(lose), candles([(1.2105, 1.199)]), now=T0)
        self.assertEqual(self.row(lose)["result_r"], -1.0)

    def test_sl_and_tp_in_one_candle_counts_as_loss(self):
        sid = self.add()
        self.j.settle(self.row(sid), candles([(1.121, 1.089)]), now=T0)
        self.assertEqual(self.row(sid)["status"], "LOSS")

    def test_no_touch_keeps_the_signal_open(self):
        sid = self.add()
        status = self.j.settle(
            self.row(sid), candles([(1.105, 1.095)]), now=T0 + timedelta(hours=2)
        )
        self.assertIsNone(status)
        self.assertEqual(self.row(sid)["status"], "OPEN")

    def test_candles_before_the_signal_are_ignored(self):
        sid = self.add()
        old = candles([(1.15, 1.05)], start=T0 - timedelta(hours=3))
        self.assertIsNone(
            self.j.settle(self.row(sid), old, now=T0 + timedelta(hours=1))
        )
        self.assertEqual(self.row(sid)["status"], "OPEN")

    def test_old_unresolved_signal_expires_without_a_result(self):
        sid = self.add()
        status = self.j.settle(
            self.row(sid), candles([(1.105, 1.095)]), now=T0 + timedelta(hours=73)
        )
        r = self.row(sid)
        self.assertEqual((status, r["status"]), ("EXPIRED", "EXPIRED"))
        self.assertIsNone(r["result_r"])

    def test_missing_candles_change_nothing(self):
        sid = self.add()
        self.assertIsNone(self.j.settle(self.row(sid), None, now=T0))
        self.assertEqual(self.row(sid)["status"], "OPEN")

    def test_settled_row_is_not_settled_twice(self):
        sid = self.add()
        self.j.settle(self.row(sid), candles([(1.121, 1.1)]), now=T0)
        self.assertIsNone(self.j.settle(self.row(sid), candles([(1.1, 1.085)]), now=T0))
        self.assertEqual(self.row(sid)["status"], "WIN")

    def test_manual_close_classifies_breakeven_by_r(self):
        sid = self.add()
        self.j.close_signal(sid, 1.1003, now=T0)  # +0.03R: BE
        self.assertEqual(self.row(sid)["status"], "BE")
        sid2 = self.add(symbol="GBP/USD")
        self.j.close_signal(sid2, 1.105, now=T0)  # +0.5R
        self.assertEqual(self.row(sid2)["status"], "WIN")


def make_trades(*rs):
    """R ro'yxatidan statistika qatorlari (tartib bilan)."""
    out = []
    for i, r in enumerate(rs):
        status = "WIN" if r > 0.05 else "LOSS" if r < -0.05 else "BE"
        out.append(
            {
                "status": status,
                "result_r": r,
                "closed_at": f"2026-12-0{i + 1} 12:00:00",
                "id": i + 1,
            }
        )
    return out


class ShadowStatisticsTests(unittest.TestCase):
    def test_three_trade_example_has_exact_expectancy_and_profit_factor(self):
        st = sj.compute_stats(make_trades(2.0, -1.0, 1.0))
        p, w, loss = 2 / 3, 1.5, 1.0
        self.assertEqual(st["trades"], 3)
        self.assertEqual((st["wins"], st["losses"], st["be"]), (2, 1, 0))
        self.assertAlmostEqual(st["win_rate"], 66.6667, places=3)
        self.assertAlmostEqual(st["avg_win_r"], w, places=9)
        self.assertAlmostEqual(st["avg_loss_r"], loss, places=9)
        self.assertAlmostEqual(st["avg_r"], 2 / 3, places=9)
        self.assertAlmostEqual(st["expectancy"], p * w - (1 - p) * loss, places=9)
        self.assertAlmostEqual(st["expectancy"], 2 / 3, places=9)
        self.assertAlmostEqual(st["profit_factor"], 3.0, places=9)
        self.assertEqual(st["profit_factor_text"], "3.00")
        self.assertAlmostEqual(st["total_r"], 2.0, places=9)

    def test_max_drawdown_and_consecutive_losses(self):
        st = sj.compute_stats(make_trades(1.0, -1.0, -1.0, -1.0, 2.0, -1.0))
        # kumulyativ: 1,0,-1,-2,0,-1 ; cho'qqi 1 -> eng past -2 => DD 3R
        self.assertAlmostEqual(st["max_drawdown_r"], 3.0, places=9)
        self.assertEqual(st["max_consecutive_losses"], 3)

    def test_drawdown_counts_from_the_start_when_first_trades_lose(self):
        st = sj.compute_stats(make_trades(-1.0, -1.0, 3.0))
        self.assertAlmostEqual(st["max_drawdown_r"], 2.0, places=9)
        self.assertEqual(st["max_consecutive_losses"], 2)

    def test_breakeven_trades_count_as_trades_but_not_as_wins_or_losses(self):
        st = sj.compute_stats(make_trades(2.0, 0.0, -1.0, 0.0))
        self.assertEqual(
            (st["trades"], st["wins"], st["losses"], st["be"]), (4, 1, 1, 2)
        )
        self.assertAlmostEqual(st["win_rate"], 25.0)
        self.assertAlmostEqual(st["expectancy"], 0.25 * 2.0 - 0.25 * 1.0, places=9)
        self.assertAlmostEqual(st["profit_factor"], 2.0, places=9)

    def test_no_losses_gives_an_infinite_profit_factor_text(self):
        st = sj.compute_stats(make_trades(1.0, 2.0))
        self.assertIsNone(st["profit_factor"])
        self.assertEqual(st["profit_factor_text"], "∞")
        self.assertEqual(st["max_consecutive_losses"], 0)
        self.assertAlmostEqual(st["max_drawdown_r"], 0.0)

    def test_empty_input_is_all_zero_not_an_error(self):
        st = sj.compute_stats([])
        self.assertEqual(st["trades"], 0)
        self.assertEqual(
            (st["win_rate"], st["expectancy"], st["avg_r"]), (0.0, 0.0, 0.0)
        )
        self.assertIsNone(st["profit_factor"])
        self.assertEqual(st["profit_factor_text"], "—")

    def test_open_and_expired_rows_are_not_trades(self):
        rows = make_trades(1.0) + [
            {"status": "OPEN", "result_r": None, "closed_at": None, "id": 90},
            {
                "status": "EXPIRED",
                "result_r": None,
                "closed_at": "2026-12-09 00:00:00",
                "id": 91,
            },
        ]
        self.assertEqual(sj.compute_stats(rows)["trades"], 1)

    def test_statistics_are_json_safe(self):
        json.dumps(sj.compute_stats(make_trades(1.0, 2.0)), allow_nan=False)
        json.dumps(sj.compute_stats([]), allow_nan=False)


class ShadowReportTests(ShadowCase):
    def settle_at(self, verdict, r_target, minutes, symbol="EUR/USD"):
        """Berilgan R (2, -1, 1) bilan yopilgan signal yaratadi."""
        entry = 1.1
        tp = {2.0: 1.12, 1.0: 1.11}.get(r_target, 1.12)
        sid = self.add(
            verdict,
            symbol=symbol,
            entry=entry,
            sl=1.09,
            tp1=tp,
            now=T0 + timedelta(minutes=minutes),
        )
        hit = (tp + 0.001, 1.1) if r_target > 0 else (1.101, 1.089)
        self.j.settle(
            self.row(sid),
            candles([hit], start=T0 + timedelta(minutes=minutes)),
            now=T0 + timedelta(minutes=minutes + 15),
        )
        return sid

    def build(self):
        self.settle_at("APPROVE", 2.0, 0)
        self.settle_at("APPROVE", -1.0, 90, symbol="GBP/USD")
        self.settle_at("REJECT", -1.0, 180, symbol="USD/CHF")
        self.settle_at("REJECT", 1.0, 270, symbol="AUD/USD")
        self.add("NO_AI", symbol="NZD/USD", now=T0 + timedelta(minutes=400))
        self.add(
            "APPROVE", symbol="USD/CAD", now=T0 + timedelta(minutes=500)
        )  # hali ochiq
        return self.j.report(since=T0 - timedelta(days=1), until=T0 + timedelta(days=1))

    def test_report_has_approve_reject_and_all_groups(self):
        rep = self.build()
        self.assertEqual([g["group"] for g in rep], ["APPROVE", "REJECT", "BARCHA"])

    def test_group_numbers_split_by_ai_verdict(self):
        rep = {g["group"]: g for g in self.build()}
        self.assertEqual(rep["APPROVE"]["trades"], 2)
        self.assertAlmostEqual(rep["APPROVE"]["expectancy"], 0.5, places=9)  # (+2 -1)/2
        self.assertAlmostEqual(rep["APPROVE"]["profit_factor"], 2.0, places=9)
        self.assertEqual(rep["REJECT"]["trades"], 2)
        self.assertAlmostEqual(rep["REJECT"]["expectancy"], 0.0, places=9)  # (-1 +1)/2
        self.assertAlmostEqual(rep["REJECT"]["profit_factor"], 1.0, places=9)
        self.assertEqual(rep["BARCHA"]["trades"], 4)  # NO_AI ochiq: hisobga kirmaydi
        self.assertAlmostEqual(rep["BARCHA"]["total_r"], 1.0, places=9)

    def test_open_signals_are_counted_separately(self):
        rep = {g["group"]: g for g in self.build()}
        self.assertEqual(rep["APPROVE"]["open"], 1)
        self.assertEqual(rep["BARCHA"]["open"], 2)

    def test_period_filter_excludes_old_and_future_rows(self):
        self.build()
        none = self.j.report(since=T0 + timedelta(days=2), until=T0 + timedelta(days=3))
        self.assertEqual([g["trades"] for g in none], [0, 0, 0])


class WeeklyReportScriptTests(ShadowCase):
    def make(self):
        for verdict, hit, mins, sym in (
            ("APPROVE", (1.121, 1.1), 0, "EUR/USD"),
            ("APPROVE", (1.101, 1.089), 60, "GBP/USD"),
            ("REJECT", (1.101, 1.089), 120, "USD/CHF"),
        ):
            sid = self.add(verdict, symbol=sym, now=T0 + timedelta(minutes=mins))
            self.j.settle(
                self.row(sid),
                candles([hit], start=T0 + timedelta(minutes=mins)),
                now=T0 + timedelta(minutes=mins + 15),
            )

    def run_script(self, *extra):
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "weekly_report_script",
            os.path.join(
                os.path.dirname(__file__), "..", "scripts", "weekly_report.py"
            ),
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out = self.path("weekly_report.csv")
        argv = [
            "--db",
            self.path("shadow.db"),
            "--out",
            out,
            "--now",
            "2026-12-12T00:00:00",
            *extra,
        ]
        return mod.main(argv), out

    def test_script_writes_a_csv_with_three_groups(self):
        import csv

        self.make()
        code, out = self.run_script()
        self.assertEqual(code, 0)
        with open(out, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual([r["group"] for r in rows], ["APPROVE", "REJECT", "BARCHA"])
        approve = rows[0]
        self.assertEqual(approve["trades"], "2")
        self.assertEqual(approve["win_rate_pct"], "50.00")
        self.assertEqual(approve["expectancy_r"], "0.5000")
        self.assertEqual(approve["profit_factor"], "2.00")
        self.assertEqual(approve["max_drawdown_r"], "1.00")
        self.assertEqual(rows[2]["trades"], "3")
        for col in ("avg_r", "max_consecutive_losses", "period_from", "period_to"):
            self.assertIn(col, approve)

    def test_script_creates_missing_output_folder(self):
        self.make()
        out = self.path(os.path.join("nested", "dir", "r.csv"))
        import importlib.util

        spec = importlib.util.spec_from_file_location(
            "wr2",
            os.path.join(
                os.path.dirname(__file__), "..", "scripts", "weekly_report.py"
            ),
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual(
            mod.main(
                [
                    "--db",
                    self.path("shadow.db"),
                    "--out",
                    out,
                    "--now",
                    "2026-12-12T00:00:00",
                ]
            ),
            0,
        )
        self.assertTrue(os.path.isfile(out))

    def test_script_window_can_exclude_everything(self):
        import csv

        self.make()
        code, out = self.run_script("--days", "1")  # 2026-12-11 dan keyin: hech narsa
        self.assertEqual(code, 0)
        with open(out, newline="", encoding="utf-8") as fh:
            self.assertTrue(all(r["trades"] == "0" for r in csv.DictReader(fh)))

    def test_script_rejects_bad_arguments(self):
        self.make()
        for extra in (["--days", "0"], ["--days", "abc"]):
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                self.run_script(*extra)

    def test_csv_cells_cannot_start_a_spreadsheet_formula(self):
        import csv

        self.make()
        _, out = self.run_script()
        with open(out, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                for value in row.values():
                    self.assertFalse(str(value).startswith(("=", "+", "@")), value)


class MT5OnFillHookTests(MT5Case):
    """MT5Client.on_fill: muvaffaqiyatli bitimdan keyin (simvol, yo'nalish, narx)."""

    def test_hook_receives_symbol_side_and_fill_price(self):
        client = self.make_client()
        calls = []
        client.on_fill = lambda sym, side, px: calls.append((sym, side, px))
        self.assertTrue(client.open_trade("EUR/USD", "buy", 0.01, SL, TP)["ok"])
        self.assertEqual(len(calls), 1)
        sym, side, px = calls[0]
        self.assertIn("EURUSD", sym.replace("/", "").upper())
        self.assertEqual(side, "BUY")
        self.assertEqual(px, self.fake.orders[0][1]["price"])

    def test_sell_side_is_reported(self):
        client = self.make_client()
        calls = []
        client.on_fill = lambda sym, side, px: calls.append(side)
        client.open_trade("EUR/USD", "sell", 0.01, TP, SL)
        self.assertEqual(calls, ["SELL"])

    def test_failing_hook_never_breaks_the_trade(self):
        client = self.make_client()

        def boom(*_a):
            raise RuntimeError("journal down")

        client.on_fill = boom
        self.assertTrue(client.open_trade("EUR/USD", "buy", 0.01, SL, TP)["ok"])

    def test_hook_is_not_called_when_the_trade_is_refused(self):
        client = self.make_client(mt5_enabled="1")
        self.fake.deals[1001] = [deal(-400.0)]
        calls = []
        client.on_fill = lambda *a: calls.append(a)
        self.assertFalse(client.open_trade("EUR/USD", "buy", 0.01, SL, TP)["ok"])
        self.assertEqual(calls, [])

    def test_no_hook_is_the_default_and_works(self):
        client = self.make_client()
        self.assertIsNone(client.on_fill)
        self.assertTrue(client.open_trade("EUR/USD", "buy", 0.01, SL, TP)["ok"])


# ── bot.py: soya jurnali ulanishi ─────────────────────────────────────────────
class BotSig:
    direction = "buy"
    entry = 1.1
    sl = 1.09
    tp1 = 1.115
    tp2 = 1.125
    tp3 = 1.14
    quality = 80.0
    reason = "BOS + FVG"


def bot_df(n=120, base=1.1):
    """Sintetik 15m shamlar (oxirgi sham yopilishi ~base)."""
    import pandas as pd

    idx = pd.date_range(
        T0 - timedelta(minutes=15 * n), periods=n, freq="15min", tz="UTC"
    )
    close = [base + 0.0001 * ((i % 7) - 3) for i in range(n)]
    return pd.DataFrame(
        {
            "open": close,
            "high": [c + 0.0005 for c in close],
            "low": [c - 0.0005 for c in close],
            "close": close,
            "volume": [1.0] * n,
        },
        index=idx,
    )


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@unittest.skipIf(GeminiBot is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class BotCase(TempDirCase, unittest.IsolatedAsyncioTestCase):
    """GeminiBot ni __init__ siz yig'adi (tarmoq/Telegram/MT5 yo'q)."""

    def make_bot(self, ai=(True, "TASDIQLANDI"), with_shadow=True):
        from unittest.mock import AsyncMock, MagicMock

        from utils.signal_gate import SignalGate

        bot = object.__new__(GeminiBot)
        bot.cfg = {"symbols": ["EUR/USD", "BTC/USDT"], "timeframe": "1h", "smc": {}}
        bot.bot_state = {
            "settings": {"ai_review_enabled": True},
            "symbols": {"EUR/USD": {"price": 1.1}, "BTC/USDT": {"price": 60000.0}},
        }
        bot.lock = threading.Lock()
        bot.db = MagicMock()
        bot.db.get_setting.return_value = "GEMINI"
        bot.telegram = MagicMock()
        bot.telegram.send = AsyncMock()
        bot.telegram.ai.evaluate_trade_signal = AsyncMock(return_value=ai)
        bot.trades = MagicMock()
        bot.trades.process_and_send_signal = AsyncMock()
        bot.news = MagicMock()
        bot.news.blocking_events = AsyncMock(return_value=[])
        bot.signal_gate = SignalGate(60)
        bot._utcnow = lambda: T0
        bot.shadow = sj.ShadowJournal(self.path("shadow.db")) if with_shadow else None
        patcher = mock.patch(
            "core.indicator.GeminiIndicator.draw_chart_bytes", return_value=PNG_BYTES
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return bot

    def rows(self, bot):
        return bot.shadow.recent(50)


@unittest.skipIf(GeminiBot is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class BotShadowRecordingTests(BotCase):
    async def test_ai_approved_signal_is_journaled_as_approve(self):
        bot = self.make_bot(ai=(True, "TASDIQLANDI"))
        status, _ = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(status, "ok")
        (row,) = self.rows(bot)
        self.assertEqual(row["ai_verdict"], "APPROVE")
        self.assertEqual(
            (row["symbol"], row["direction"], row["timeframe"]),
            ("EUR/USD", "BUY", "1h"),
        )
        self.assertEqual(
            (row["entry"], row["sl"], row["tp1"], row["tp2"]), (1.1, 1.09, 1.115, 1.125)
        )
        self.assertEqual(row["quality_score"], 80.0)
        self.assertEqual(row["status"], "OPEN")
        self.assertTrue(row["session"])  # sessiya nomi doim yoziladi
        self.assertEqual(row["timestamp_utc"], "2026-12-09 10:00:00")

    async def test_ai_rejected_signal_is_journaled_as_reject(self):
        bot = self.make_bot(ai=(False, "RAD ETILDI: zaif"))
        status, _ = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(status, "ai_rejected")
        (row,) = self.rows(bot)
        self.assertEqual(row["ai_verdict"], "REJECT")

    async def test_ai_error_is_not_a_verdict_and_is_not_journaled(self):
        bot = self.make_bot(ai=(False, "❌ Barcha API kalitlar band."))
        status, _ = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(status, "ai_error")
        self.assertEqual(self.rows(bot), [])

    async def test_ai_switched_off_journals_no_ai(self):
        bot = self.make_bot()
        bot.bot_state["settings"]["ai_review_enabled"] = False
        status, _ = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(status, "ok")
        self.assertEqual([r["ai_verdict"] for r in self.rows(bot)], ["NO_AI"])

    async def test_news_blocked_signal_is_not_journaled(self):
        bot = self.make_bot()
        bot.news.blocking_events.return_value = [
            {"country": "US", "event": "NFP", "minutes_to": 5}
        ]
        status, _ = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(status, "news_blocked")
        self.assertEqual(self.rows(bot), [])

    async def test_journal_failure_never_blocks_the_signal(self):
        bot = self.make_bot()
        bot.shadow = mock.Mock()
        bot.shadow.record_signal.side_effect = RuntimeError("disk full")
        status, reason = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual((status, reason), ("ok", "TASDIQLANDI"))

    async def test_bot_without_a_journal_works_as_before(self):
        bot = self.make_bot(with_shadow=False)
        status, _ = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(status, "ok")

    async def _webhook(self, bot, **over):
        import time

        item = {
            "symbol": "EUR/USD",
            "direction": "buy",
            "entry": 1.1,
            "sl": 1.09,
            "tp1": 1.115,
            "reason": "TV",
            "received_at": time.time(),
        }
        item.update(over)
        return await bot._process_webhook_item(item)

    async def test_approved_webhook_signal_is_journaled(self):
        bot = self.make_bot(ai=(True, "TASDIQLANDI"))
        self.assertEqual(await self._webhook(bot), "sent")
        self.assertEqual([r["ai_verdict"] for r in self.rows(bot)], ["APPROVE"])

    async def test_rejected_webhook_signal_is_journaled(self):
        bot = self.make_bot(ai=(False, "RAD ETILDI"))
        self.assertEqual(await self._webhook(bot), "rejected")
        self.assertEqual([r["ai_verdict"] for r in self.rows(bot)], ["REJECT"])

    async def test_webhook_ai_error_and_invalid_items_are_not_journaled(self):
        bot = self.make_bot(ai=(False, "❌ AI band"))
        self.assertEqual(await self._webhook(bot), "ai_error")
        self.assertEqual(await self._webhook(bot, sl=1.2), "invalid")
        self.assertEqual(self.rows(bot), [])


@unittest.skipIf(GeminiBot is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class BotShadowOutcomeTests(BotCase):
    def exchange(self, frames):
        """symbol -> DataFrame; chaqiruvlar ro'yxati ham yuritiladi."""
        calls = []

        async def fetch(symbol, timeframe, limit=100, **kw):
            calls.append((symbol, timeframe, limit))
            got = frames.get(symbol)
            if isinstance(got, Exception):
                raise got
            return got

        return calls, mock.Mock(fetch_ohlcv=fetch)

    def add(self, bot, symbol="EUR/USD", verdict="APPROVE", **over):
        args = dict(
            symbol=symbol,
            direction="buy",
            timeframe="1h",
            entry=1.1,
            sl=1.09,
            tp1=1.12,
            tp2=None,
            ai_verdict=verdict,
            now=T0 - timedelta(hours=1),
        )
        args.update(over)
        return bot.shadow.record_signal(**args)

    async def test_tick_settles_winners_and_losers_from_candle_extremes(self):
        bot = self.make_bot()
        win = self.add(bot, "EUR/USD")
        lose = self.add(bot, "GBP/USD", verdict="REJECT")
        start = T0 - timedelta(minutes=45)
        calls, bot.exchange = self.exchange(
            {
                "EUR/USD": candles([(1.121, 1.1)], start=start),
                "GBP/USD": candles([(1.101, 1.089)], start=start),
            }
        )
        settled = await bot._shadow_outcome_tick()
        self.assertEqual(settled, 2)
        self.assertEqual(bot.shadow.get(win)["result_r"], 2.0)
        self.assertEqual(bot.shadow.get(lose)["result_r"], -1.0)
        self.assertTrue(all(tf == "15m" for _s, tf, _n in calls))

    async def test_one_fetch_per_symbol_even_with_many_open_signals(self):
        bot = self.make_bot()
        self.add(bot, "EUR/USD", entry=1.1, sl=1.09, tp1=1.12)
        self.add(bot, "EUR/USD", entry=1.105, sl=1.095, tp1=1.125)
        calls, bot.exchange = self.exchange({"EUR/USD": candles([(1.101, 1.099)])})
        await bot._shadow_outcome_tick()
        self.assertEqual(len(calls), 1)

    async def test_exchange_failure_keeps_signals_open(self):
        bot = self.make_bot()
        sid = self.add(bot)
        _calls, bot.exchange = self.exchange({"EUR/USD": RuntimeError("timeout")})
        self.assertEqual(await bot._shadow_outcome_tick(), 0)
        self.assertEqual(bot.shadow.get(sid)["status"], "OPEN")

    async def test_tick_without_a_journal_is_a_noop(self):
        bot = self.make_bot(with_shadow=False)
        self.assertEqual(await bot._shadow_outcome_tick(), 0)


@unittest.skipIf(GeminiBot is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class BotShadowFillHookTests(BotCase):
    def test_mt5_fill_updates_the_journaled_signal_with_slippage(self):
        bot = self.make_bot()
        sid = bot.shadow.record_signal(
            symbol="EUR/USD",
            direction="buy",
            timeframe="1h",
            entry=1.1,
            sl=1.09,
            tp1=1.12,
            ai_verdict="APPROVE",
            now=T0,
        )
        bot._on_mt5_fill("EURUSD", "BUY", 1.10020)
        row = bot.shadow.get(sid)
        self.assertAlmostEqual(row["actual_fill"], 1.1002)
        self.assertAlmostEqual(row["slippage_pips"], 2.0, places=3)

    def test_fill_hook_never_raises(self):
        bot = self.make_bot()
        bot.shadow = mock.Mock()
        bot.shadow.record_fill.side_effect = RuntimeError("db locked")
        bot._on_mt5_fill("EURUSD", "BUY", 1.1)  # istisno chiqmasligi kerak

    def test_hook_is_installed_on_every_mt5_client(self):
        bot = self.make_bot()
        a, b = mc.MT5Client.__new__(mc.MT5Client), mc.MT5Client.__new__(mc.MT5Client)
        a.on_fill = b.on_fill = None
        bot.telegram.mt5, bot.trades.mt5 = a, b
        bot._wire_shadow_hooks()
        self.assertEqual(a.on_fill, bot._on_mt5_fill)
        self.assertEqual(b.on_fill, bot._on_mt5_fill)

    def test_wiring_without_journal_or_mt5_is_harmless(self):
        bot = self.make_bot(with_shadow=False)
        bot.telegram.mt5 = None
        bot.trades.mt5 = None
        bot._wire_shadow_hooks()


# ── 4-vazifa: grafik saqlash va tahlil xulosasi (utils/chart_store.py) ─────────
class SanitizeSymbolTests(unittest.TestCase):
    def test_ordinary_symbols(self):
        cases = {
            "EUR/USD": "EUR_USD",
            "XAU/USD": "XAU_USD",
            "BTC/USDT": "BTC_USDT",
            "EURUSDm": "EURUSDm",
            "BTC-USD": "BTC-USD",
        }
        for raw, expected in cases.items():
            self.assertEqual(chart_store.sanitize_symbol(raw), expected, raw)

    def test_path_traversal_attempts_become_harmless_names(self):
        for raw in (
            "../../etc/passwd",
            "..\\..\\windows\\system32",
            "/etc/shadow",
            "C:\\boot.ini",
            "a/../../b",
            "....//....//x",
            "EUR/USD\x00.png",
            "%2e%2e%2fsecret",
        ):
            name = chart_store.sanitize_symbol(raw)
            with self.subTest(raw=raw):
                self.assertRegex(name, r"^[A-Za-z0-9_-]+$")
                self.assertNotIn("..", name)
                self.assertTrue(0 < len(name) <= 40)

    def test_empty_unicode_and_reserved_names_get_safe_fallbacks(self):
        for raw in ("", None, "   ", "///", "..", "тест/символ", "💥"):
            name = chart_store.sanitize_symbol(raw)
            self.assertRegex(name, r"^[A-Za-z0-9_-]+$", repr(raw))
        for reserved in ("CON", "nul", "COM1", "lpt9", "AUX"):
            name = chart_store.sanitize_symbol(reserved)
            self.assertNotEqual(name.upper(), reserved.upper())

    def test_very_long_names_are_cut(self):
        self.assertLessEqual(len(chart_store.sanitize_symbol("A" * 500)), 40)

    def test_filename_has_png_extension(self):
        self.assertEqual(chart_store.chart_filename("EUR/USD"), "EUR_USD.png")


class SaveChartTests(TempDirCase):
    PNG = b"\x89PNG\r\n\x1a\n" + b"abc" * 20

    def test_png_is_stored_under_the_sanitized_name(self):
        url = chart_store.save_chart(self.PNG, "EUR/USD", base_dir=self.tmp)
        self.assertRegex(url, r"^/static/charts/EUR_USD\.png\?v=\d+$")
        with open(self.path("EUR_USD.png"), "rb") as fh:
            self.assertEqual(fh.read(), self.PNG)

    def test_new_version_overwrites_and_leaves_no_temp_files(self):
        chart_store.save_chart(self.PNG, "EUR/USD", base_dir=self.tmp)
        newer = self.PNG + b"zzz"
        chart_store.save_chart(newer, "EUR/USD", base_dir=self.tmp)
        with open(self.path("EUR_USD.png"), "rb") as fh:
            self.assertEqual(fh.read(), newer)
        self.assertEqual(os.listdir(self.tmp), ["EUR_USD.png"])

    def test_non_png_empty_and_oversized_data_is_refused(self):
        for bad in (None, b"", "text", b"GIF89a....", b"\x89PNG", self.PNG[:7]):
            self.assertIsNone(chart_store.save_chart(bad, "EUR/USD", base_dir=self.tmp))
        big = self.PNG + b"0" * (chart_store.MAX_PNG_BYTES + 1)
        self.assertIsNone(chart_store.save_chart(big, "EUR/USD", base_dir=self.tmp))
        self.assertEqual(os.listdir(self.tmp), [])

    def test_hostile_symbol_cannot_escape_the_folder(self):
        inner = self.path("charts")
        chart_store.save_chart(self.PNG, "../../evil", base_dir=inner)
        self.assertEqual(os.listdir(self.tmp), ["charts"])
        (name,) = os.listdir(inner)
        self.assertRegex(name, r"^[A-Za-z0-9_-]+\.png$")

    def test_creates_the_folder_when_missing(self):
        target = self.path("a/b/c")
        self.assertIsNotNone(
            chart_store.save_chart(self.PNG, "XAU/USD", base_dir=target)
        )
        self.assertTrue(os.path.isfile(os.path.join(target, "XAU_USD.png")))

    def test_unwritable_folder_returns_none_instead_of_raising(self):
        blocker = self.path("file.txt")
        with open(blocker, "w") as fh:
            fh.write("x")
        self.assertIsNone(
            chart_store.save_chart(
                self.PNG, "EUR/USD", base_dir=os.path.join(blocker, "sub")
            )
        )

    def test_default_folder_is_static_charts_in_the_project_root(self):
        norm = chart_store.charts_dir().replace("\\", "/")
        self.assertTrue(norm.endswith("/static/charts"), norm)

    def test_public_url_check(self):
        self.assertTrue(chart_store.is_chart_url("/static/charts/EUR_USD.png?v=17"))
        self.assertTrue(chart_store.is_chart_url("/static/charts/EUR_USD.png"))
        for bad in (
            None,
            "",
            "javascript:alert(1)",
            "//evil.com/x.png",
            "/static/charts/../x.png",
            "/static/charts/a.png?v=1&x=<b>",
            "http://evil/static/charts/a.png",
            "/static/charts/a b.png",
            "/static/other/a.png",
        ):
            self.assertFalse(chart_store.is_chart_url(bad), bad)


class FiboZoneTests(unittest.TestCase):
    @staticmethod
    def frame(low, high, last):
        import pandas as pd

        n = 120
        highs = [high] + [high - 0.0001] * (n - 1)
        lows = [low] + [low + 0.0001] * (n - 1)
        close = [(low + high) / 2] * (n - 1) + [last]
        return pd.DataFrame({"high": highs, "low": lows, "close": close})

    def test_zones_follow_the_indicator_thresholds(self):
        self.assertEqual(chart_store.fibo_zone(self.frame(1.0, 2.0, 1.2)), "discount")
        self.assertEqual(chart_store.fibo_zone(self.frame(1.0, 2.0, 1.8)), "premium")
        self.assertEqual(
            chart_store.fibo_zone(self.frame(1.0, 2.0, 1.5)), "equilibrium"
        )

    def test_flat_or_missing_data_is_neutral(self):
        self.assertEqual(chart_store.fibo_zone(self.frame(1.0, 1.0, 1.0)), "neutral")
        self.assertEqual(chart_store.fibo_zone(None), "neutral")

    def test_agrees_with_the_indicator_for_many_prices(self):
        from core.indicator import GeminiIndicator

        ind = GeminiIndicator({})
        for last in (1.05, 1.2, 1.35, 1.5, 1.7, 1.9):
            df = self.frame(1.0, 2.0, last)
            rng_hi = df["high"].rolling(100).max().iloc[-1]
            rng_lo = df["low"].rolling(100).min().iloc[-1]
            self.assertEqual(
                chart_store.fibo_zone(df),
                ind._get_fibo_zone(rng_lo, rng_hi, last),
                last,
            )


class SmcSummaryTests(unittest.TestCase):
    def make(self, **over):
        args = dict(
            direction="buy",
            entry=1.1,
            sl=1.09,
            tp1=1.115,
            tp2=1.125,
            tp3=1.14,
            quality=80.0,
            reason="BOS + FVG",
            session="London killzone",
            fibo_zone="discount",
            htf_trend="bullish",
            ai_verdict="APPROVE",
        )
        args.update(over)
        return chart_store.build_smc_summary(**args)

    def test_summary_has_the_monitoring_fields(self):
        sm = self.make()
        self.assertEqual(sm["direction"], "BUY")
        self.assertEqual(sm["session"], "London killzone")
        self.assertEqual(sm["fibo_zone"], "discount")
        self.assertEqual(sm["quality"], 80.0)
        self.assertEqual((sm["entry"], sm["sl"], sm["tp1"]), (1.1, 1.09, 1.115))
        self.assertAlmostEqual(sm["rr"], 1.5, places=6)
        self.assertEqual(sm["ai_verdict"], "APPROVE")
        self.assertEqual(sm["htf_trend"], "bullish")

    def test_bad_numbers_become_none_and_json_stays_valid(self):
        sm = self.make(entry=float("nan"), tp2=None, quality="abc", tp3=float("inf"))
        self.assertIsNone(sm["entry"])
        self.assertIsNone(sm["tp2"])
        self.assertIsNone(sm["quality"])
        self.assertIsNone(sm["tp3"])
        self.assertIsNone(sm["rr"])
        json.dumps(sm, allow_nan=False)

    def test_text_is_capped_and_control_characters_removed(self):
        sm = self.make(reason="A" * 5000 + "\x00\x07", session="x\x1b[31m")
        self.assertLessEqual(len(sm["reason"]), chart_store.TEXT_LIMIT)
        self.assertNotIn("\x00", sm["reason"])
        self.assertNotIn("\x1b", sm["session"])

    def test_unknown_direction_is_blank(self):
        self.assertEqual(self.make(direction="hold")["direction"], "")

    def test_clean_text_keeps_newlines_and_markup_as_plain_data(self):
        raw = "a\nb <script>alert(1)</script>"
        self.assertEqual(chart_store.clean_text(raw), raw)
        self.assertEqual(chart_store.clean_text(None), "")
        self.assertEqual(chart_store.clean_text(12), "12")


class RiskSnapshotTests(WeeklyBase):
    """MT5Client.risk_snapshot(): dashboard uchun kunlik/haftalik/umumiy holat."""

    def test_healthy_account_reports_all_three_guards_ok(self):
        client = self.make_client()
        snap = client.risk_snapshot()
        self.assertTrue(snap["connected"])
        self.assertFalse(snap["kill_switch"])
        self.assertEqual(snap["blocked"], [])
        for name in ("daily", "weekly", "total"):
            self.assertTrue(snap[name]["ok"], name)
        self.assertEqual(snap["weekly"]["limit_pct"], 6.0)
        self.assertEqual(snap["total"]["limit_pct"], 12.0)
        self.assertEqual(snap["total"]["peak_equity"], 600.0)

    def test_weekly_breach_is_reported_and_alerts_immediately(self):
        client = self.make_client()
        self.fake.deals[1001] = [deal(-40.0, self.MONDAY)]
        snap = client.risk_snapshot()
        self.assertTrue(snap["kill_switch"])
        self.assertIn("weekly", snap["blocked"])
        self.assertGreater(snap["weekly"]["dd_pct"], 6.0)
        alerts = client.drain_alerts()
        self.assertTrue(any("Haftalik" in a for a in alerts))
        client.risk_snapshot()  # qayta so'rov: spam yo'q
        self.assertEqual(client.drain_alerts(), [])

    def test_total_latch_is_visible_in_the_snapshot(self):
        client = self.make_client({1001: 700.0})
        client.risk_snapshot()  # pik = 700
        acc = self.fake.accounts[1001]
        acc.balance = acc.equity = acc.margin_free = 600.0
        snap = client.risk_snapshot()
        self.assertIn("total", snap["blocked"])
        self.assertTrue(snap["total"]["kill_switch"])

    def test_disconnected_or_disabled_mt5_gives_a_quiet_snapshot(self):
        client = self.make_client(mt5_enabled="0")
        snap = client.risk_snapshot()
        self.assertEqual(snap["connected"], False)
        self.assertEqual(snap["kill_switch"], False)
        self.assertEqual(snap["blocked"], [])

    def test_snapshot_is_json_safe_and_has_no_account_number(self):
        client = self.make_client()
        text = json.dumps(client.risk_snapshot(), allow_nan=False)
        self.assertNotIn("1001", text)
        self.assertNotIn("login", text)

    def test_disabled_limits_are_shown_as_off(self):
        client = self.make_client(mt5_weekly_dd_pct="0", mt5_total_dd_pct="0")
        snap = client.risk_snapshot()
        self.assertEqual(snap["weekly"]["limit_pct"], 0.0)
        self.assertEqual(snap["total"]["limit_pct"], 0.0)
        self.assertTrue(snap["weekly"]["ok"] and snap["total"]["ok"])


class DashboardSummaryTests(ShadowCase):
    def test_summary_has_groups_and_recent_rows_and_is_json_safe(self):
        sid = self.add("APPROVE")
        self.j.settle(
            self.row(sid), candles([(1.121, 1.1)]), now=T0 + timedelta(hours=1)
        )
        self.add("REJECT", symbol="GBP/USD", now=T0 + timedelta(minutes=30))
        out = sj.dashboard_summary(
            self.j, now=T0 + timedelta(hours=2), days=7, recent=10
        )
        self.assertEqual(
            [g["group"] for g in out["groups"]], ["APPROVE", "REJECT", "BARCHA"]
        )
        approve = out["groups"][0]
        self.assertEqual(approve["trades"], 1)
        self.assertEqual(approve["expectancy"], 2.0)
        self.assertEqual(approve["profit_factor_text"], "∞")
        self.assertEqual(out["window_days"], 7)
        self.assertEqual(len(out["recent"]), 2)
        newest = out["recent"][0]
        self.assertEqual(newest["symbol"], "GBP/USD")
        self.assertEqual(newest["ai_verdict"], "REJECT")
        self.assertEqual(newest["status"], "OPEN")
        self.assertIsNone(newest["result_r"])
        json.dumps(out, allow_nan=False)

    def test_recent_rows_expose_only_display_fields(self):
        self.add("APPROVE")
        row = sj.dashboard_summary(self.j, now=T0, days=7)["recent"][0]
        self.assertEqual(
            set(row),
            {
                "id",
                "time",
                "symbol",
                "direction",
                "ai_verdict",
                "status",
                "result_r",
                "quality",
                "session",
                "slippage_pips",
            },
        )

    def test_empty_journal_gives_zero_groups_not_an_error(self):
        out = sj.dashboard_summary(self.j, now=T0, days=7)
        self.assertEqual([g["trades"] for g in out["groups"]], [0, 0, 0])
        self.assertEqual(out["recent"], [])


@unittest.skipIf(GeminiBot is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class BotAnalysisPublishTests(BotCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(
            chart_store, "charts_dir", return_value=self.path("charts")
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        saver = mock.patch("bot.save_state")
        self.saved = saver.start()
        self.addCleanup(saver.stop)

    def state(self, bot, symbol="EUR/USD"):
        return bot.bot_state["symbols"][symbol]

    async def test_chart_is_saved_and_state_filled_after_the_ai_review(self):
        bot = self.make_bot()
        await bot._review_signal("EUR/USD", BotSig(), bot_df())
        st = self.state(bot)
        self.assertRegex(st["chart_url"], r"^/static/charts/EUR_USD\.png\?v=\d+$")
        with open(self.path("charts/EUR_USD.png"), "rb") as fh:
            self.assertEqual(fh.read(), PNG_BYTES)
        self.assertEqual(st["last_analysis_time"], "2026-12-09 10:00:00")
        sm = st["smc_summary"]
        self.assertEqual((sm["direction"], sm["quality"]), ("BUY", 80.0))
        self.assertEqual((sm["entry"], sm["sl"], sm["tp1"]), (1.1, 1.09, 1.115))
        self.assertIn(
            sm["fibo_zone"], ("discount", "premium", "equilibrium", "neutral")
        )
        self.assertTrue(sm["session"])
        self.assertEqual(sm["ai_verdict"], "APPROVE")
        self.assertEqual(st["ai_reason"], "TASDIQLANDI")
        self.assertTrue(self.saved.called)  # data/bot_state.json bilan sinxron

    async def test_ai_text_is_kept_raw_for_textcontent_but_telegram_copy_is_escaped(
        self,
    ):
        bot = self.make_bot(ai=(True, "TASDIQLANDI <b>x</b> & y"))
        _status, telegram_text = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(self.state(bot)["ai_reason"], "TASDIQLANDI <b>x</b> & y")
        self.assertIn("&lt;b&gt;", telegram_text)

    async def test_rejection_and_error_are_published_with_their_verdicts(self):
        bot = self.make_bot(ai=(False, "RAD ETILDI: zaif"))
        await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(self.state(bot)["smc_summary"]["ai_verdict"], "REJECT")
        self.assertEqual(self.state(bot)["ai_reason"], "RAD ETILDI: zaif")
        bot = self.make_bot(ai=(False, "❌ AI band"))
        await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(self.state(bot)["smc_summary"]["ai_verdict"], "ERROR")

    async def test_ai_off_still_publishes_the_summary_and_the_chart(self):
        """D4.2: AI o'chiq bo'lsa ham monitoring oynasi signal grafigini ko'rsatadi."""
        bot = self.make_bot()
        bot.bot_state["settings"]["ai_review_enabled"] = False
        status, _ = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        st = self.state(bot)
        self.assertEqual(status, "ok")
        self.assertEqual(st["smc_summary"]["ai_verdict"], "NO_AI")
        self.assertRegex(st["chart_url"], r"^/static/charts/EUR_USD\.png\?v=\d+$")
        self.assertTrue(
            os.path.exists(os.path.join(self.path("charts"), "EUR_USD.png"))
        )
        bot.telegram.ai.evaluate_trade_signal.assert_not_called()  # AI chaqirilmaydi

    async def test_ai_off_chart_failure_does_not_block_the_signal(self):
        bot = self.make_bot()
        bot.bot_state["settings"]["ai_review_enabled"] = False
        with mock.patch(
            "core.indicator.GeminiIndicator.draw_chart_bytes",
            side_effect=RuntimeError("matplotlib"),
        ):
            status, _ = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        st = self.state(bot)
        self.assertEqual(status, "ok")
        self.assertNotIn("chart_url", st)
        self.assertEqual(st["smc_summary"]["ai_verdict"], "NO_AI")

    async def test_ai_off_without_a_chart_library_keeps_the_summary(self):
        bot = self.make_bot()
        bot.bot_state["settings"]["ai_review_enabled"] = False
        with mock.patch(
            "core.indicator.GeminiIndicator.draw_chart_bytes", return_value=b""
        ):
            status, _ = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(status, "ok")
        self.assertNotIn("chart_url", self.state(bot))

    async def test_blocked_signals_do_not_touch_the_state(self):
        bot = self.make_bot()
        bot.news.blocking_events.return_value = [{"event": "NFP", "minutes_to": 3}]
        await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertNotIn("smc_summary", self.state(bot))

    async def test_failed_chart_keeps_the_previous_url_but_updates_the_analysis(self):
        bot = self.make_bot()
        self.state(bot)["chart_url"] = "/static/charts/EUR_USD.png?v=1"
        with mock.patch.object(chart_store, "save_chart", return_value=None):
            await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual(self.state(bot)["chart_url"], "/static/charts/EUR_USD.png?v=1")
        self.assertEqual(self.state(bot)["smc_summary"]["direction"], "BUY")

    async def test_publish_failure_never_blocks_the_signal(self):
        bot = self.make_bot()
        with mock.patch.object(
            chart_store, "build_smc_summary", side_effect=RuntimeError("x")
        ):
            status, reason = await bot._review_signal("EUR/USD", BotSig(), bot_df())
        self.assertEqual((status, reason), ("ok", "TASDIQLANDI"))

    async def test_hostile_symbol_name_stays_inside_the_charts_folder(self):
        bot = self.make_bot()
        bot.bot_state["symbols"]["../../x"] = {}
        await bot._review_signal("../../x", BotSig(), bot_df())
        self.assertEqual(os.listdir(self.tmp).count("x.png"), 0)
        for root, _dirs, files in os.walk(self.tmp):
            for name in files:
                if name.endswith(".png"):
                    self.assertTrue(root.startswith(self.path("charts")), root)


@unittest.skipIf(GeminiBot is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class BotDashboardStateTests(BotCase):
    def setUp(self):
        super().setUp()
        saver = mock.patch("bot.save_state")
        self.saved = saver.start()
        self.addCleanup(saver.stop)

    async def test_refresh_stores_risk_and_shadow_stats(self):
        bot = self.make_bot()
        snap = {
            "connected": True,
            "kill_switch": False,
            "blocked": [],
            "daily": {"ok": True},
        }
        bot.telegram.mt5 = mock.Mock(risk_snapshot=mock.Mock(return_value=snap))
        bot.shadow.record_signal(
            symbol="EUR/USD",
            direction="buy",
            timeframe="1h",
            entry=1.1,
            sl=1.09,
            tp1=1.12,
            ai_verdict="APPROVE",
            now=T0,
        )
        await bot._refresh_dashboard_state()
        self.assertEqual(bot.bot_state["risk"], snap)
        stats = bot.bot_state["shadow_stats"]
        self.assertEqual(
            [g["group"] for g in stats["groups"]], ["APPROVE", "REJECT", "BARCHA"]
        )
        self.assertEqual(len(stats["recent"]), 1)
        json.dumps(bot.bot_state["shadow_stats"], allow_nan=False)
        self.assertTrue(self.saved.called)

    async def test_mt5_failure_gives_a_safe_placeholder_and_stats_still_update(self):
        bot = self.make_bot()
        bot.telegram.mt5 = mock.Mock(
            risk_snapshot=mock.Mock(side_effect=RuntimeError("down"))
        )
        await bot._refresh_dashboard_state()
        self.assertEqual(bot.bot_state["risk"]["connected"], False)
        self.assertEqual(bot.bot_state["risk"]["kill_switch"], False)
        self.assertIn("shadow_stats", bot.bot_state)

    async def test_non_dict_snapshot_is_ignored(self):
        bot = self.make_bot()
        bot.telegram.mt5 = mock.Mock(risk_snapshot=mock.Mock(return_value=mock.Mock()))
        await bot._refresh_dashboard_state()
        self.assertEqual(bot.bot_state["risk"]["connected"], False)

    async def test_no_mt5_and_no_journal_is_harmless(self):
        bot = self.make_bot(with_shadow=False)
        bot.telegram.mt5 = None
        await bot._refresh_dashboard_state()
        self.assertNotIn("shadow_stats", bot.bot_state)


# ── 4-vazifa: dashboard (Flask test client) ───────────────────────────────────
DASH_PASSWORD = "test-parol-123"
GOOD_URL = "/static/charts/EUR_USD.png?v=1765000000"


def dash_state():
    return {
        "ai_requests": [],
        "terminal": {"balance": 5000.0},
        "signals_log": [{"symbol": "EUR/USD", "side": "BUY"}],
        "last_ai_report": "XAU/USD: tahlil",
        "symbols": {
            "EUR/USD": {
                "price": 1.1,
                "htf_trend": "bullish",
                "chart_url": GOOD_URL,
                "last_analysis_time": "2026-12-09 10:00:00",
                "ai_reason": "TASDIQLANDI: OB + FVG mos",
                "smc_summary": {
                    "direction": "BUY",
                    "session": "London killzone",
                    "fibo_zone": "discount",
                    "quality": 80.0,
                    "entry": 1.1,
                    "sl": 1.09,
                    "tp1": 1.115,
                    "tp2": 1.125,
                    "tp3": 1.14,
                    "rr": 1.5,
                    "htf_trend": "bullish",
                    "ai_verdict": "APPROVE",
                    "reason": "BOS + FVG",
                },
            },
            "XAU/USD": {"price": 2650.5},
        },
        "risk": {
            "connected": True,
            "kill_switch": False,
            "blocked": [],
            "daily": {"ok": True, "dd_pct": 0.4, "limit_pct": 3.0},
            "weekly": {"ok": True, "dd_pct": 1.2, "limit_pct": 6.0},
            "total": {
                "ok": True,
                "dd_pct": 2.0,
                "limit_pct": 12.0,
                "equity": 980.0,
                "peak_equity": 1000.0,
                "kill_switch": False,
            },
        },
        "shadow_stats": {
            "updated": "2026-12-09 10:00:00",
            "window_days": 7,
            "groups": [{"group": "APPROVE", "trades": 2, "expectancy": 0.5}],
            "recent": [],
        },
    }


class DashboardCase(TempDirCase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(
            os.environ,
            {"DASHBOARD_PASSWORD": DASH_PASSWORD, "DASHBOARD_SECRET_KEY": "k" * 48},
        )
        env.start()
        self.addCleanup(env.stop)
        for name in ("PYTHONANYWHERE_DOMAIN", "DASHBOARD_SYNC_STATE", "WEBHOOK_SECRET"):
            os.environ.pop(name, None)
        self.static = self.path("static")
        os.makedirs(os.path.join(self.static, "charts"))
        self.png = b"\x89PNG\r\n\x1a\n" + b"chart-bytes" * 5
        with open(os.path.join(self.static, "charts", "EUR_USD.png"), "wb") as fh:
            fh.write(self.png)
        with open(self.path("secret.txt"), "w") as fh:
            fh.write("TOP-SECRET")
        patcher = mock.patch.object(dashboard, "_STATIC_DIR", self.static)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.state = dash_state()
        self.app = dashboard.create_app(
            self.state, {"symbols": ["EUR/USD", "XAU/USD"]}, threading.Lock()
        )
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()

    def login(self, client=None, password=DASH_PASSWORD):
        client = client or self.client
        return client.post(
            "/login",
            data={"password": password},
            environ_base={"REMOTE_ADDR": "10.1.1.1"},
        )


class DashboardLoginTests(DashboardCase):
    def test_wrong_password_does_not_log_in(self):
        resp = self.login(password="boshqa")
        self.assertNotEqual(resp.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertFalse(sess.get("logged"))

    def test_correct_password_logs_in_and_redirects_home(self):
        resp = self.login()
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp.headers["Location"].endswith("/"))
        with self.client.session_transaction() as sess:
            self.assertTrue(sess.get("logged"))

    def test_home_redirects_to_login_when_logged_out(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])

    def test_home_renders_the_monitoring_window_when_logged_in(self):
        self.login()
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.content_type.startswith("text/html"))
        body = resp.get_data(as_text=True)
        self.assertIn("Analiz so'rash", body)
        self.assertIn("PANIC", body)
        self.assertIn("/api/symbols_data", body)

    def test_unauthenticated_api_calls_are_refused(self):
        self.assertEqual(
            self.client.get("/api/symbols_data").get_json(), {"err": "unauth"}
        )
        for path in ("/api/request_ai", "/api/panic"):
            self.assertEqual(
                self.client.post(path, json={}).get_json(), {"err": "unauth"}
            )
        self.assertEqual(self.state["ai_requests"], [])
        self.assertNotIn("panic_request", self.state)


class DashboardApiTests(DashboardCase):
    def setUp(self):
        super().setUp()
        self.login()

    def data(self):
        return self.client.get("/api/symbols_data").get_json()

    def test_symbol_entry_carries_chart_analysis_and_reason(self):
        sym = self.data()["symbols"]["EUR/USD"]
        self.assertEqual(sym["chart_url"], GOOD_URL)
        self.assertEqual(sym["last_analysis_time"], "2026-12-09 10:00:00")
        self.assertEqual(sym["ai_reason"], "TASDIQLANDI: OB + FVG mos")
        self.assertEqual(sym["smc_summary"]["session"], "London killzone")
        self.assertEqual(sym["smc_summary"]["fibo_zone"], "discount")
        self.assertEqual(sym["smc_summary"]["quality"], 80.0)
        self.assertEqual(
            (sym["smc_summary"]["sl"], sym["smc_summary"]["tp1"]), (1.09, 1.115)
        )
        self.assertEqual(sym["price"], "1.1")
        self.assertEqual(sym["signal_state"], "BUY")
        self.assertEqual(sym["quality"], 80.0)
        self.assertEqual(sym["htf_trend"], "bullish")

    def test_symbol_without_analysis_has_empty_defaults(self):
        sym = self.data()["symbols"]["XAU/USD"]
        self.assertIsNone(sym["chart_url"])
        self.assertIsNone(sym["smc_summary"])
        self.assertEqual(sym["ai_reason"], "")
        self.assertEqual(sym["last_analysis_time"], "")
        self.assertEqual(sym["signal_state"], "NONE")
        self.assertIsNone(sym["quality"])

    def test_risk_and_kill_switch_status_are_exposed(self):
        data = self.data()
        self.assertFalse(data["risk"]["kill_switch"])
        self.assertEqual(data["risk"]["weekly"]["limit_pct"], 6.0)
        self.state["risk"]["kill_switch"] = True
        self.state["risk"]["blocked"] = ["total"]
        data = self.data()
        self.assertTrue(data["risk"]["kill_switch"])
        self.assertEqual(data["risk"]["blocked"], ["total"])

    def test_missing_risk_and_stats_do_not_break_the_api(self):
        del self.state["risk"], self.state["shadow_stats"]
        data = self.data()
        self.assertFalse(data["risk"]["connected"])
        self.assertFalse(data["risk"]["kill_switch"])
        self.assertEqual(data["shadow_stats"]["groups"], [])

    def test_shadow_statistics_are_passed_through(self):
        stats = self.data()["shadow_stats"]
        self.assertEqual(stats["groups"][0]["group"], "APPROVE")
        self.assertEqual(stats["window_days"], 7)

    def test_old_fields_still_exist_for_backward_compatibility(self):
        data = self.data()
        for key in ("symbols", "terminal", "signals", "last_ai_report"):
            self.assertIn(key, data)
        self.assertEqual(data["terminal"]["balance"], 5000.0)
        self.assertEqual(data["signals"], [{"symbol": "EUR/USD", "side": "BUY"}])

    def test_response_is_json_not_html(self):
        resp = self.client.get("/api/symbols_data")
        self.assertTrue(resp.content_type.startswith("application/json"))

    def test_hostile_text_is_data_only_and_bounded(self):
        evil = "<script>alert(1)</script><img src=x onerror=alert(2)>"
        self.state["symbols"]["EUR/USD"]["ai_reason"] = evil + "A" * 100000 + "\x00\x07"
        reason = self.data()["symbols"]["EUR/USD"]["ai_reason"]
        self.assertTrue(reason.startswith(evil))
        self.assertLessEqual(len(reason), chart_store.TEXT_LIMIT)
        self.assertNotIn("\x00", reason)

    def test_unsafe_chart_urls_are_dropped(self):
        for bad in (
            "javascript:alert(1)",
            "//evil.example/x.png",
            "/static/charts/../../x.png",
            "http://evil.example/a.png",
            "/static/charts/a.png?v=1&x=<b>",
            12,
            ["x"],
        ):
            self.state["symbols"]["EUR/USD"]["chart_url"] = bad
            self.assertIsNone(self.data()["symbols"]["EUR/USD"]["chart_url"], bad)

    def test_summary_is_whitelisted_and_numbers_are_sane(self):
        self.state["symbols"]["EUR/USD"]["smc_summary"].update(
            evil="<b>x</b>", entry=float("nan"), tp3=float("inf"), quality="abc"
        )
        sm = self.data()["symbols"]["EUR/USD"]["smc_summary"]
        self.assertNotIn("evil", sm)
        self.assertIsNone(sm["entry"])
        self.assertIsNone(sm["tp3"])
        self.assertIsNone(sm["quality"])
        self.state["symbols"]["EUR/USD"]["smc_summary"] = "not-a-dict"
        self.assertIsNone(self.data()["symbols"]["EUR/USD"]["smc_summary"])

    def test_odd_symbol_entries_do_not_crash_the_endpoint(self):
        self.state["symbols"]["BAD"] = "oops"
        self.state["symbols"]["NOPRICE"] = {"price": None}
        data = self.data()
        self.assertIn("EUR/USD", data["symbols"])
        self.assertEqual(data["symbols"]["NOPRICE"]["price"], "0.000")

    def test_price_text_keeps_forex_gold_and_crypto_precision(self):
        self.state["symbols"]["EUR/USD"]["price"] = 1.10234
        self.state["symbols"]["XAU/USD"]["price"] = 2650.55
        self.state["symbols"]["BTC/USDT"] = {"price": 97012.5}
        syms = self.data()["symbols"]
        self.assertEqual(syms["EUR/USD"]["price"], "1.10234")
        self.assertEqual(syms["XAU/USD"]["price"], "2650.55")
        self.assertEqual(syms["BTC/USDT"]["price"], "97012.5")

    def test_display_order_is_sent_separately_from_the_object(self):
        data = self.data()
        self.assertEqual(data["order"], ["EUR/USD", "XAU/USD"])

    def test_sync_keys_cover_the_new_state(self):
        for key in ("risk", "shadow_stats", "symbols"):
            self.assertIn(key, dashboard._SYNC_KEYS)
        self.assertNotIn("panic_request", dashboard._SYNC_KEYS)

    def test_state_file_sync_brings_in_chart_fields(self):
        os.makedirs(self.path("data"))
        fresh = dash_state()
        fresh["symbols"]["EUR/USD"]["ai_reason"] = "dan fayl"
        with open(self.path("data/bot_state.json"), "w") as fh:
            json.dump(fresh, fh)
        cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, cwd)
        with mock.patch.dict(os.environ, {"DASHBOARD_SYNC_STATE": "1"}):
            sym = self.data()["symbols"]["EUR/USD"]
        self.assertEqual(sym["ai_reason"], "dan fayl")


class DashboardActionTests(DashboardCase):
    def setUp(self):
        super().setUp()
        self.login()

    def test_request_ai_queues_a_valid_request(self):
        resp = self.client.post(
            "/api/request_ai", json={"type": "technical", "symbol": "EUR/USD"}
        )
        self.assertEqual(resp.get_json(), {"ok": True})
        self.assertEqual(
            self.state["ai_requests"], [{"type": "technical", "symbol": "EUR/USD"}]
        )

    def test_request_ai_defaults_are_kept(self):
        self.client.post("/api/request_ai", json={})
        self.assertEqual(self.state["ai_requests"][0]["symbol"], "XAU/USD")

    def test_request_ai_rejects_unknown_symbols_and_junk_types(self):
        for body in (
            {"symbol": "../../etc/passwd"},
            {"symbol": "DOGE/USD"},
            {"symbol": ["EUR/USD"]},
            {"type": "x" * 100},
            {"type": "<script>"},
            {"type": 5},
        ):
            resp = self.client.post("/api/request_ai", json=body)
            self.assertEqual(resp.status_code, 400, body)
        self.assertEqual(self.state["ai_requests"], [])

    def test_panic_sets_the_flag(self):
        self.assertEqual(self.client.post("/api/panic").get_json(), {"ok": True})
        self.assertTrue(self.state["panic_request"])


class DashboardStaticProtectionTests(DashboardCase):
    def test_charts_need_a_login(self):
        resp = self.client.get("/static/charts/EUR_USD.png")
        self.assertEqual(resp.status_code, 401)
        self.assertNotIn(b"chart-bytes", resp.data)

    def test_logged_in_user_gets_the_png(self):
        self.login()
        resp = self.client.get("/static/charts/EUR_USD.png?v=1")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.content_type, "image/png")
        self.assertEqual(resp.data, self.png)
        self.assertIn("private", resp.headers.get("Cache-Control", ""))

    def test_default_flask_static_route_is_not_left_public(self):
        for rule in self.app.url_map.iter_rules():
            if rule.rule.startswith("/static"):
                view = self.app.view_functions[rule.endpoint]
                self.assertNotEqual(view.__module__, "flask.app", rule.rule)
        self.assertEqual(self.client.get("/static/anything.js").status_code, 401)

    def test_path_traversal_never_reaches_files_outside_static(self):
        self.login()
        for path in (
            "/static/../secret.txt",
            "/static/charts/../../secret.txt",
            "/static/%2e%2e/secret.txt",
            "/static/..%2fsecret.txt",
            "/static/charts/..%5c..%5csecret.txt",
            "/static//etc/passwd",
        ):
            resp = self.client.get(path)
            self.assertNotEqual(resp.status_code, 200, path)
            self.assertNotIn(b"TOP-SECRET", resp.data, path)

    def test_missing_files_are_404_for_logged_in_users(self):
        self.login()
        self.assertEqual(self.client.get("/static/charts/NOPE.png").status_code, 404)

    def test_login_page_works_without_any_static_file(self):
        self.assertEqual(self.client.get("/login").status_code, 200)


class IndexTemplateTests(unittest.TestCase):
    PATH = os.path.join(os.path.dirname(__file__), "..", "templates", "index.html")

    @classmethod
    def setUpClass(cls):
        with open(cls.PATH, encoding="utf-8") as fh:
            cls.html = fh.read()

    def test_no_raw_html_injection_apis_are_used(self):
        for banned in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "document.write",
            "eval(",
            "new Function",
            'setTimeout("',
            'setInterval("',
        ):
            self.assertNotIn(banned, self.html, banned)

    def test_dynamic_text_goes_through_textcontent(self):
        self.assertIn("textContent", self.html)

    def test_no_jinja_delimiters_that_flask_would_try_to_evaluate(self):
        for token in ("{{", "{%", "{#"):
            self.assertNotIn(token, self.html, token)

    def test_has_the_required_controls_and_endpoints(self):
        for needle in (
            "backdrop-filter",
            "/api/symbols_data",
            "/api/request_ai",
            "/api/panic",
            "Analiz so'rash",
            "PANIC",
            "prefers-reduced-motion",
            "viewport",
        ):
            self.assertIn(needle, self.html, needle)

    def test_no_external_resources_are_loaded(self):
        import re

        self.assertIsNone(re.search(r"(src|href)\s*=\s*[\"']https?://", self.html))
        self.assertNotIn("@import", self.html)

    def test_chart_image_is_set_only_from_validated_api_urls(self):
        self.assertIn("CHART_URL_RE", self.html)
        self.assertIn("CHART_URL_RE.test(url)", self.html)


@unittest.skipIf(GeminiBot is None, "bot.py import qilinmadi (to'liq loyiha kerak)")
class BotDashboardRequestTests(BotCase):
    """Dashboarddan kelgan so'rovda chat_id yo'q: natija birinchi adminga ketadi."""

    def make(self, text="Tahlil <b>x</b> & y"):
        from unittest.mock import AsyncMock

        bot = self.make_bot()
        bot.exchange = mock.Mock(fetch_ohlcv=AsyncMock(return_value=None))
        bot.telegram.send_action = AsyncMock()
        bot.telegram.get_ai_analysis = AsyncMock(return_value=text)
        bot.telegram.admins = ["555"]
        return bot

    async def test_request_without_chat_id_goes_to_the_first_admin(self):
        bot = self.make()
        await bot._handle_ai({"type": "technical", "symbol": "EUR/USD"})
        bot.telegram.send_action.assert_awaited_once()
        self.assertEqual(bot.telegram.send_action.await_args.args[0], "555")
        self.assertEqual(bot.telegram.send.await_args.kwargs["cid"], "555")

    async def test_existing_chat_id_is_respected(self):
        bot = self.make()
        await bot._handle_ai(
            {"type": "technical", "symbol": "EUR/USD", "chat_id": "777"}
        )
        self.assertEqual(bot.telegram.send.await_args.kwargs["cid"], "777")

    async def test_dashboard_gets_the_raw_report_text(self):
        bot = self.make()
        await bot._handle_ai({"type": "technical", "symbol": "EUR/USD"})
        report = bot.bot_state["last_ai_report"]
        self.assertIn("EUR/USD", report)
        self.assertIn("Tahlil <b>x</b> & y", report)  # xom matn (faqat textContent)
        telegram_text = bot.telegram.send.await_args.args[0]
        self.assertIn("&lt;b&gt;", telegram_text)  # Telegram nusxasi escape qilingan


# ═════════════════════════════════════════════════════════════════════════════
# v27.6 ning o'z qabul testlari (1:1; faqat muhit o'zgaruvchisi tiklanadi)
# ═════════════════════════════════════════════════════════════════════════════
from pathlib import Path  # noqa: E402

from utils import shadow_journal  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class _MemDB:
    def __init__(self, initial=None):
        self._data = dict(initial or {})

    def get_setting(self, key, default=""):
        return self._data.get(key, default)

    def set_setting(self, key, value):
        self._data[key] = str(value)


class TestWordPlanCompliance(unittest.TestCase):
    """titan_full_v27.6_mukammal.zip dagi tests/test_word_plan_compliance.py."""

    def test_risk_settings_max_pos_weekly_total(self):
        db = _MemDB()
        ok, _ = risk_settings.set_value(db, "max_pos", "2")
        self.assertTrue(ok)
        self.assertEqual(db.get_setting("mt5_max_pos_per_symbol"), "2")

        ok_frac, _ = risk_settings.set_value(db, "max_pos", "1.5")
        self.assertFalse(ok_frac)

        ok_wk, _ = risk_settings.set_value(db, "weekly_dd", "5.5")
        self.assertTrue(ok_wk)
        self.assertEqual(db.get_setting("mt5_weekly_dd_pct"), "5.5")

        ok_tot, _ = risk_settings.set_value(db, "total_dd", "10")
        self.assertTrue(ok_tot)
        self.assertEqual(db.get_setting("mt5_total_dd_pct"), "10.0")

    def test_weekly_loss_and_total_drawdown_kill_switch(self):
        # Haftalik limit 6% (baza $1000 -> byudjet $60)
        ok, rem, _ = risk_guard.weekly_loss_check(-30.0, 1000.0, 6.0, new_risk_usd=20.0)
        self.assertTrue(ok)
        self.assertAlmostEqual(rem, 30.0)

        # $30 zarar + $35 yangi risk > $60 -> bloklanadi
        ok2, _rem2, msg2 = risk_guard.weekly_loss_check(
            -30.0, 1000.0, 6.0, new_risk_usd=35.0
        )
        self.assertFalse(ok2)
        self.assertIn("Haftalik zarar limiti", msg2)

        # Umumiy Drawdown 12%: pik $1000, joriy $880 -> -12.0% -> kill-switch
        ok3, dd3, msg3 = risk_guard.total_drawdown_check(1000.0, 880.0, 12.0)
        self.assertFalse(ok3)
        self.assertAlmostEqual(dd3, 12.0)
        self.assertIn("Kill-Switch", msg3)

        # Pik $1000, joriy $920 -> -8.0% -> ruxsat
        ok4, dd4, _ = risk_guard.total_drawdown_check(1000.0, 920.0, 12.0)
        self.assertTrue(ok4)
        self.assertAlmostEqual(dd4, 8.0)

    def test_shadow_journal_r_expectancy_and_pf(self):
        with tempfile.TemporaryDirectory() as tmp:
            jpath = os.path.join(tmp, "shadow.jsonl")
            # 3 ta bitim: 2 WIN (+2R, +2R), 1 LOSS (-1R) => p=2/3, W=2, L=1 => E = 1.0R, PF = 4.0
            e1 = shadow_journal.record_signal(
                "XAU/USD", "BUY", "15m", 2000.0, 1990.0, 2020.0,
                ai_verdict="APPROVE", quality_score=85.0, journal_path=jpath,
            )  # fmt: skip
            e2 = shadow_journal.record_signal(
                "EUR/USD", "SELL", "15m", 1.1000, 1.1050, 1.0900,
                ai_verdict="APPROVE", quality_score=80.0, journal_path=jpath,
            )  # fmt: skip
            e3 = shadow_journal.record_signal(
                "BTC/USDT", "BUY", "15m", 50000.0, 49000.0, 52000.0,
                ai_verdict="REJECT", quality_score=76.0, journal_path=jpath,
            )  # fmt: skip
            self.assertTrue(
                shadow_journal.update_entry_outcome(
                    e1["id"], "WIN", exit_price=2020.0, journal_path=jpath
                )
            )
            self.assertTrue(
                shadow_journal.update_entry_outcome(
                    e2["id"], "WIN", exit_price=1.0900, journal_path=jpath
                )
            )
            self.assertTrue(
                shadow_journal.update_entry_outcome(
                    e3["id"], "LOSS", exit_price=49000.0, journal_path=jpath
                )
            )

            entries = shadow_journal.load_entries(jpath)
            summary = shadow_journal.summarize_journal(entries)
            self.assertEqual(summary["ALL"]["closed_count"], 3)
            self.assertAlmostEqual(summary["ALL"]["expectancy_r"], 1.0, places=3)
            self.assertAlmostEqual(summary["ALL"]["profit_factor"], 4.0, places=3)
            self.assertEqual(summary["APPROVE"]["wins"], 2)
            self.assertEqual(summary["REJECT"]["losses"], 1)

            csv_out = shadow_journal.export_weekly_csv(
                entries, os.path.join(tmp, "report.csv")
            )
            self.assertTrue(Path(csv_out).exists())

    def test_telegram_check_duplicates_wired(self):
        tg_text = Path(os.path.join(ROOT, "utils", "telegram.py")).read_text(
            encoding="utf-8"
        )
        self.assertIn("check_duplicates=True", tg_text)
        self.assertIn("mt5_max_pos:", tg_text)

    def test_dashboard_api_and_auth(self):
        try:
            from utils.dashboard import create_app
        except ImportError:
            self.skipTest("Flask o'rnatilmagan")

        with mock.patch.dict(os.environ, {"DASHBOARD_PASSWORD": "TestSecret123!"}):
            state = {
                "symbols": {
                    "XAU/USD": {
                        "price": 2650.5,
                        "change": 0.4,
                        "chart_url": "/api/chart/XAU_USD?t=1",
                        "ai_reason": "Bullish FVG + OTE",
                        "ai_verdict": "APPROVE",
                        "smc_summary": {"direction": "BUY", "quality": 88},
                        "last_analysis_time": "2026-12-12 10:00 UTC",
                    }
                },
                "terminal": {},
                "signals_log": [],
                "last_ai_report": "",
                "ai_requests": [],
                "panic_request": False,
            }
            app = create_app(state, {"symbols": ["XAU/USD"]}, threading.Lock())
            client = app.test_client()

            # Login'siz unauth
            r_unauth = client.get("/api/symbols_data")
            self.assertEqual(r_unauth.get_json().get("err"), "unauth")

            # Login bilan / va /api/symbols_data
            client.post(
                "/login", data={"password": "TestSecret123!"}, follow_redirects=False
            )
            r_index = client.get("/")
            self.assertEqual(r_index.status_code, 200)
            r_data = client.get("/api/symbols_data").get_json()
            self.assertEqual(
                r_data["symbols"]["XAU/USD"]["chart_url"], "/api/chart/XAU_USD?t=1"
            )
            self.assertEqual(
                r_data["symbols"]["XAU/USD"]["ai_reason"], "Bullish FVG + OTE"
            )


if __name__ == "__main__":
    unittest.main()
