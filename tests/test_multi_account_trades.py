"""Avto-savdo ikki MT5 hisobda: hisob bo'yicha lot, takroriy tekshiruv va bitimlar jadvali.

Qamrov (reja bandlari):
  1. ikki soxta hisob, har birining o'z balansi va lot natijasi;
  2. `core/manager.py` avto-savdosi `open_trade_all_accounts` ni chaqiradi, natija hisob bo'yicha yig'iladi;
  3. MT5 ulanishi qulf ostida (hisob almashganda monitor boshqa hisobning bitimini o'chirmaydi);
  4. takroriy kirish har hisobga alohida, `mt5_trades` jadvaliga hisob raqami yoziladi.

MetaTrader5 o'rniga soxta modul ishlatiladi (Windows kerak emas). `unittest` bilan yoziladi:
``python -m unittest tests.test_multi_account_trades``.
"""

import asyncio
import os
import shutil
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace as NS
from typing import Dict, List
from unittest import mock

from utils import mt5_client as mc
from utils.database import DatabaseManager

try:  # foydalanuvchining o'z fayli: bo'lmasa shu sinf o'tkazib yuboriladi
    from core.manager import TradeManager
except Exception:  # pragma: no cover - import xatosi muhitga bog'liq
    TradeManager = None

SL, TP = 1.0982, 1.1042  # BUY @1.1002, SL masofa = 20 pip
LEGACY_TRADES_DDL = """
    CREATE TABLE mt5_trades (
        ticket INTEGER PRIMARY KEY,
        symbol TEXT, direction TEXT, entry REAL, sl REAL, tp1 REAL, tp2 REAL,
        initial_volume REAL, tp1_done INTEGER DEFAULT 0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )
"""


class FakeMT5:
    """Ko'p hisobli soxta MetaTrader5: har hisobning o'z balansi va pozitsiyalari."""

    ORDER_FILLING_FOK = 0
    ORDER_FILLING_IOC = 1
    ORDER_FILLING_RETURN = 2
    ORDER_TYPE_BUY = 0
    ORDER_TYPE_SELL = 1
    ORDER_TIME_GTC = 0
    TRADE_ACTION_DEAL = 1
    TRADE_RETCODE_DONE = 10009
    POSITION_TYPE_BUY = 0

    def __init__(self, balances: Dict[int, float]) -> None:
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
        self.positions: Dict[int, List[NS]] = {}
        self.orders: List[tuple] = []

    def initialize(self, *args, **kw) -> bool:
        if kw.get("login") in self.accounts:
            self.current = kw["login"]
        return True

    def shutdown(self) -> bool:
        return True

    def login(self, login, password=None, server=None) -> bool:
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

    def symbol_select(self, name, flag) -> bool:
        return True

    def symbols_get(self):
        return []

    def symbol_info_tick(self, name):
        return NS(ask=1.1002, bid=1.1000)

    def history_deals_get(self, a, b):
        return []

    def orders_get(self):
        return []

    def positions_get(self, ticket=None):
        return list(self.positions.get(self.current, []))

    def order_send(self, req):
        self.orders.append((self.current, req))
        ticket = 1000 + len(self.orders)
        self.positions.setdefault(self.current, []).append(
            make_position(
                ticket, req["symbol"], req["type"], req["volume"], req["price"]
            )
        )
        return NS(
            retcode=self.TRADE_RETCODE_DONE,
            order=ticket,
            price=req["price"],
            comment="ok",
        )


def make_position(
    ticket, symbol="EURUSD", type_=0, volume=0.01, price=1.1002, current=None, sl=0.0
) -> NS:
    """Ochiq pozitsiya (soxta)."""
    return NS(
        ticket=ticket,
        symbol=symbol,
        type=type_,
        volume=volume,
        price_open=price,
        price_current=price if current is None else current,
        sl=sl,
        tp=0.0,
        profit=0.0,
        magic=0,
        comment="",
    )


class TempDbCase(unittest.TestCase):
    """Har test uchun vaqtinchalik SQLite fayl."""

    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="titan_ma_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db_path = os.path.join(self.tmp, "bot.db")
        self.db = DatabaseManager(self.db_path)

    def rows(self, sql: str, params=()) -> list:
        conn = sqlite3.connect(self.db_path)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def add(self, ticket, login=None, symbol="EURUSD", tp1=1.1042):
        self.db.add_mt5_trade(
            ticket, symbol, "buy", 1.1002, SL, tp1, 1.1062, 0.06, login=login
        )


class TradeLoginStorageTests(TempDbCase):
    """`mt5_trades` jadvali hisob raqamini saqlaydi; bitimlar hisoblar orasida aralashmaydi."""

    def test_add_trade_stores_explicit_login(self):
        self.add(500, login=1001)
        trades = self.db.get_active_mt5_trades()
        self.assertEqual([(t["ticket"], t["login"]) for t in trades], [(500, 1001)])

    def test_add_trade_defaults_to_active_login_setting(self):
        self.db.set_setting("mt5_login", "1002")
        self.add(501)
        self.assertEqual(self.db.get_active_mt5_trades()[0]["login"], 1002)

    def test_unparsable_login_is_stored_as_zero(self):
        for bad in ("", "abc", "-5", "12 34", None):
            with self.subTest(bad=bad):
                self.db.set_setting("mt5_login", "")
                self.add(502, login=bad)
                self.assertEqual(self.db.get_active_mt5_trades()[-1]["login"], 0)
                self.db.delete_mt5_trade(502)

    def test_numeric_string_login_is_accepted(self):
        self.add(503, login="1001")
        self.assertEqual(self.db.get_active_mt5_trades()[0]["login"], 1001)

    def test_same_ticket_on_two_accounts_keeps_both_rows(self):
        self.add(500, login=1001)
        self.add(500, login=1002)
        got = sorted((t["ticket"], t["login"]) for t in self.db.get_active_mt5_trades())
        self.assertEqual(got, [(500, 1001), (500, 1002)])

    def test_same_ticket_same_account_is_replaced_not_duplicated(self):
        self.add(500, login=1001, tp1=1.1042)
        self.add(500, login=1001, tp1=1.1099)
        trades = self.db.get_active_mt5_trades()
        self.assertEqual(len(trades), 1)
        self.assertAlmostEqual(trades[0]["tp1"], 1.1099)

    def test_filter_returns_only_that_account_and_unknown_login_rows(self):
        self.add(1, login=1001)
        self.add(2, login=1002)
        self.add(3, login=0)
        got = {t["ticket"] for t in self.db.get_active_mt5_trades(login=1001)}
        self.assertEqual(got, {1, 3})

    def test_no_filter_returns_everything(self):
        self.add(1, login=1001)
        self.add(2, login=1002)
        self.assertEqual(len(self.db.get_active_mt5_trades()), 2)

    def test_mark_tp1_done_is_per_account(self):
        self.add(500, login=1001)
        self.add(500, login=1002)
        self.db.mark_mt5_tp1_done(500, login=1002)
        done = {t["login"]: t["tp1_done"] for t in self.db.get_active_mt5_trades()}
        self.assertEqual(done, {1001: False, 1002: True})

    def test_delete_is_per_account(self):
        self.add(500, login=1001)
        self.add(500, login=1002)
        self.db.delete_mt5_trade(500, login=1001)
        self.assertEqual([t["login"] for t in self.db.get_active_mt5_trades()], [1002])

    def test_delete_without_login_removes_the_ticket_everywhere(self):
        """Eski chaqiruvlar (login berilmaydi) avvalgidek ishlaydi."""
        self.add(500, login=1001)
        self.add(500, login=1002)
        self.add(501, login=1001)
        self.db.delete_mt5_trade(500)
        self.assertEqual([t["ticket"] for t in self.db.get_active_mt5_trades()], [501])

    def test_mark_without_login_marks_the_ticket_everywhere(self):
        self.add(500, login=1001)
        self.add(500, login=1002)
        self.db.mark_mt5_tp1_done(500)
        self.assertTrue(all(t["tp1_done"] for t in self.db.get_active_mt5_trades()))

    def test_values_are_parametrized(self):
        evil = "x'); DROP TABLE mt5_trades;--"
        self.add(504, login=1001, symbol=evil)
        self.assertEqual(self.db.get_active_mt5_trades()[0]["symbol"], evil)
        self.assertEqual(len(self.rows("SELECT * FROM mt5_trades")), 1)


class TradeTableMigrationTests(unittest.TestCase):
    """Eski jadval (`ticket` yagona kalit, hisob ustuni yo'q) ma'lumot yo'qotmasdan yangilanadi."""

    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="titan_mig_")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db_path = os.path.join(self.tmp, "legacy.db")
        conn = sqlite3.connect(self.db_path)
        conn.execute(LEGACY_TRADES_DDL)
        conn.execute("CREATE TABLE stats (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO stats VALUES ('mt5_login', '1001')")
        conn.execute(
            "INSERT INTO mt5_trades (ticket, symbol, direction, entry, sl, tp1, tp2,"
            " initial_volume, tp1_done) VALUES (700, 'EURUSD', 'buy', 1.1, 1.09, 1.12,"
            " 1.13, 0.05, 1)"
        )
        conn.execute(
            "INSERT INTO mt5_trades (ticket, symbol, direction, entry, sl, tp1, tp2,"
            " initial_volume, tp1_done) VALUES (701, 'XAUUSD', 'sell', 2000, 2010,"
            " 1990, 1980, 0.02, 0)"
        )
        conn.commit()
        conn.close()

    def test_legacy_rows_survive_and_get_the_active_login(self):
        db = DatabaseManager(self.db_path)
        trades = {t["ticket"]: t for t in db.get_active_mt5_trades()}
        self.assertEqual(set(trades), {700, 701})
        self.assertEqual({t["login"] for t in trades.values()}, {1001})
        self.assertTrue(trades[700]["tp1_done"])
        self.assertFalse(trades[701]["tp1_done"])
        self.assertAlmostEqual(trades[700]["initial_volume"], 0.05)

    def test_legacy_rows_without_known_login_get_zero(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("DELETE FROM stats WHERE key = 'mt5_login'")
        conn.commit()
        conn.close()
        db = DatabaseManager(self.db_path)
        self.assertEqual({t["login"] for t in db.get_active_mt5_trades()}, {0})

    def test_migration_is_idempotent(self):
        DatabaseManager(self.db_path)
        db = DatabaseManager(self.db_path)
        self.assertEqual(len(db.get_active_mt5_trades()), 2)

    def test_after_migration_same_ticket_fits_two_accounts(self):
        db = DatabaseManager(self.db_path)
        db.add_mt5_trade(700, "EURUSD", "buy", 1.1, 1.09, 1.12, 1.13, 0.05, login=1002)
        logins = sorted(
            t["login"] for t in db.get_active_mt5_trades() if t["ticket"] == 700
        )
        self.assertEqual(logins, [1001, 1002])

    def test_no_leftover_temporary_table(self):
        DatabaseManager(self.db_path)
        conn = sqlite3.connect(self.db_path)
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
        conn.close()
        self.assertNotIn("mt5_trades_legacy", names)

    def test_fresh_database_has_login_column(self):
        db = DatabaseManager(os.path.join(self.tmp, "fresh.db"))
        conn = sqlite3.connect(db.db_path)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(mt5_trades)")]
        conn.close()
        self.assertIn("login", cols)


class MultiAccountCase(TempDbCase):
    """Haqiqiy baza + haqiqiy MT5Client + soxta MetaTrader5 (ikki hisob)."""

    BALANCES = {1001: 600.0, 1002: 1500.0}

    def setUp(self) -> None:
        super().setUp()
        self.fake = FakeMT5(self.BALANCES)
        for patcher in (
            mock.patch.object(mc, "mt5", self.fake),
            mock.patch.object(mc, "MT5_AVAILABLE", True),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.db.set_setting("mt5_enabled", "1")
        self.client = mc.MT5Client(self.db)
        for i, login in enumerate(self.BALANCES):
            self.client.add_or_update_account(login, "pw", "S", set_active=(i == 0))
        self.client.connect_account(self.account_id(1001), set_active=True)

    def account_id(self, login: int) -> int:
        return next(a["id"] for a in self.client.list_accounts() if a["login"] == login)

    def switch(self, login: int) -> None:
        ok, msg = self.client.connect_account(self.account_id(login), set_active=True)
        self.assertTrue(ok, msg)


class MonitorPerAccountTests(MultiAccountCase):
    """Auto-BU/Partial monitori faqat ulangan hisobning bitimlariga tegadi."""

    def run_monitor(self) -> List[str]:
        with mock.patch.object(
            self.client, "close_position", return_value=(True, "yopildi")
        ) as close, mock.patch.object(
            self.client, "modify_sl_tp", return_value=(True, "ok")
        ) as modify:
            events = self.client.process_breakeven_and_partial()
        self.close_calls, self.modify_calls = (
            close.call_args_list,
            modify.call_args_list,
        )
        return events

    def test_switching_account_does_not_delete_other_accounts_trades(self):
        self.add(500, login=1001)
        self.add(600, login=1002)
        self.fake.positions[1001] = [make_position(500)]
        self.fake.positions[1002] = [make_position(600)]
        self.switch(1002)
        self.run_monitor()
        self.assertEqual(
            sorted((t["ticket"], t["login"]) for t in self.db.get_active_mt5_trades()),
            [(500, 1001), (600, 1002)],
        )

    def test_closed_trade_of_connected_account_is_removed(self):
        self.add(500, login=1001)
        self.add(600, login=1002)
        self.fake.positions[1002] = []  # 600 yopilgan
        self.switch(1002)
        self.run_monitor()
        self.assertEqual(
            [(t["ticket"], t["login"]) for t in self.db.get_active_mt5_trades()],
            [(500, 1001)],
        )

    def test_same_ticket_on_two_accounts_only_connected_one_is_processed(self):
        self.add(500, login=1001)
        self.add(500, login=1002)
        self.fake.positions[1001] = [make_position(500, current=1.1000)]
        self.fake.positions[1002] = [make_position(500, volume=0.06, current=1.1050)]
        self.switch(1002)
        events = self.run_monitor()
        self.assertEqual(len(events), 1)
        self.assertIn("#500", events[0])
        done = {t["login"]: t["tp1_done"] for t in self.db.get_active_mt5_trades()}
        self.assertEqual(done, {1001: False, 1002: True})
        self.assertEqual(len(self.close_calls), 1)
        self.assertEqual(len(self.modify_calls), 1)

    def test_other_account_is_processed_after_switching_back(self):
        self.add(500, login=1001)
        self.fake.positions[1001] = [make_position(500, volume=0.06, current=1.1050)]
        self.switch(1002)
        self.assertEqual(self.run_monitor(), [])
        self.switch(1001)
        self.assertEqual(len(self.run_monitor()), 1)
        self.assertTrue(self.db.get_active_mt5_trades()[0]["tp1_done"])

    def test_unknown_login_rows_follow_the_connected_account(self):
        self.add(500, login=0)
        self.fake.positions[1001] = [make_position(500, volume=0.06, current=1.1050)]
        self.assertEqual(len(self.run_monitor()), 1)

    def test_connected_login_helper(self):
        self.assertEqual(self.client.connected_login(), 1001)
        self.switch(1002)
        self.assertEqual(self.client.connected_login(), 1002)


@unittest.skipIf(TradeManager is None, "core/manager.py import qilinmadi")
class ManagerTwoAccountsTests(MultiAccountCase):
    """Avto-savdo: har hisobga o'z lot, takroriy tekshiruv va bitim yozuvi hisob bo'yicha."""

    def setUp(self) -> None:
        super().setUp()
        self.db.set_setting("mt5_auto_trade", "ON")
        # Bu sinf bitta-TP oqimini tekshiradi; TP-split (3 leg) tests/test_tp_split.py da.
        self.db.set_setting("mt5_tp_split", "OFF")
        self.messages: List[str] = []
        outer = self

        class Notifier:
            async def send(self, text, **kw):
                outer.messages.append(text)

            async def send_photo(self, photo=None, caption="", **kw):
                outer.messages.append(caption)

        self.manager = TradeManager({}, self.db, Notifier())
        # Menejer o'z MT5Client ini yaratadi: u ham bir xil baza va soxta MT5 bilan ishlaydi.
        self.assertEqual(len(self.manager.mt5.list_accounts()), 2)

    def signal(self, entry=1.1002):
        return NS(
            direction="buy",
            entry=entry,
            sl=SL,
            tp1=1.1032,
            tp2=TP,
            tp3=1.1082,
            quality=90.0,
            reason="test",
            timestamp="12:00",
        )

    def send(self, entry=1.1002) -> str:
        self.messages.clear()
        asyncio.run(
            self.manager.process_and_send_signal("EUR/USD", self.signal(entry), {})
        )
        return "\n".join(self.messages)

    def test_each_account_gets_its_own_lot(self):
        text = self.send()
        lots = {login: req["volume"] for login, req in self.fake.orders}
        self.assertEqual(lots, {1001: 0.06, 1002: 0.15})
        self.assertIn("hisob 1001", text)
        self.assertIn("hisob 1002", text)

    def test_only_active_account_trade_is_tracked_with_its_login(self):
        self.send()
        trades = self.db.get_active_mt5_trades()
        self.assertEqual([t["login"] for t in trades], [1001])
        self.assertAlmostEqual(trades[0]["initial_volume"], 0.06)

    def test_second_signal_is_blocked_on_both_accounts(self):
        self.send(1.1002)
        placed = len(self.fake.orders)
        text = self.send(1.1003)
        self.assertEqual(len(self.fake.orders), placed)
        self.assertEqual(text.count("takroriy"), 2)

    def test_duplicate_on_one_account_does_not_block_the_other(self):
        self.fake.positions[1001] = [make_position(900)]
        self.send()
        self.assertEqual([login for login, _ in self.fake.orders], [1002])

    def test_active_account_is_restored_after_auto_trade(self):
        self.send()
        self.assertEqual(self.client.connected_login(), 1001)
        self.assertEqual(self.db.get_setting("mt5_login"), "1001")

    def test_small_account_is_skipped_without_blocking_the_big_one(self):
        self.fake.accounts[1001].balance = self.fake.accounts[1001].equity = 70.0
        text = self.send()
        self.assertEqual([login for login, _ in self.fake.orders], [1002])
        self.assertIn("Avto-savdo ochilmadi (hisob 1001)", text)

    def test_manager_calls_all_accounts_with_duplicate_check(self):
        with mock.patch.object(
            self.manager.mt5, "open_trade_all_accounts", return_value=[]
        ) as call:
            self.send()
        self.assertTrue(call.called)
        self.assertIs(call.call_args.kwargs.get("check_duplicates"), True)
        self.assertEqual(call.call_args.kwargs.get("comment"), "Titan Auto")


if __name__ == "__main__":
    unittest.main()
