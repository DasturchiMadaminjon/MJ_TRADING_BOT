import os
import sys
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE not in sys.path:
    sys.path.insert(0, BASE)

# Stub MetaTrader5 before importing utils.mt5_client
mock_mt5 = MagicMock()
mock_mt5.TRADE_ACTION_DEAL = 1
mock_mt5.ORDER_TYPE_BUY = 0
mock_mt5.ORDER_TYPE_SELL = 1
mock_mt5.POSITION_TYPE_BUY = 0
mock_mt5.POSITION_TYPE_SELL = 1
mock_mt5.ORDER_TIME_GTC = 0
mock_mt5.ORDER_FILLING_IOC = 1
mock_mt5.ORDER_FILLING_FOK = 2
mock_mt5.ORDER_FILLING_RETURN = 0
mock_mt5.TRADE_RETCODE_DONE = 10009
sys.modules["MetaTrader5"] = mock_mt5
for _mod in ("utils.lot_sizing", "utils.mt5_stats", "utils.risk_guard", "utils.spread_guard"):
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

from utils.database import DatabaseManager
from utils import mt5_client as mt5_mod
from utils.mt5_client import MT5Client


class _FakeLotSizing:
    @staticmethod
    def lot_for_risk(equity, risk_perc, sl_dist, t_size, t_val, vol_min, vol_max, step):
        return 0.018, ""

    @staticmethod
    def risk_check(vol, equity, sl_dist, t_size, t_val, cap_pct):
        return True, 1.0, 1.0, ""


class _FakeRiskGuard:
    @staticmethod
    def parse_pct(val, default):
        try:
            return float(val)
        except Exception:
            return default

    @staticmethod
    def day_budget_check(pnl, base, limit, risk_usd):
        return True, 100.0, ""

    @staticmethod
    def week_budget_check(pnl, base, limit, risk_usd):
        return True, 100.0, ""

    @staticmethod
    def open_risk_total(items, unknown_usd=0.0):
        return 0.0

    @staticmethod
    def total_risk_check(open_usd, risk_usd, equity, max_open_pct):
        return True, 1.0, ""


class TestTPSplit(unittest.TestCase):
    def setUp(self):
        # utils.mt5_client could already be imported (mt5=None) by another test module
        _pin = patch.object(mt5_mod, "mt5", mock_mt5)
        _pin.start()
        self.addCleanup(_pin.stop)
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmpdir.name, "test.db")
        self.db = DatabaseManager(self.db_path)
        self.db.set_setting("mt5_login", "337358492")
        self.db.set_setting("mt5_server", "Test-Server")
        self.db.set_setting("mt5_max_pos_per_symbol", "1")
        self.db.set_setting("mt5_dollar_tp", "0")
        self.db.set_setting("mt5_dollar_sl", "0")

    def tearDown(self):
        self.tmpdir.cleanup()

    def test_split_0018_step_0001(self):
        legs = MT5Client.split_volume_for_targets(
            0.018, [("TP1", 1.0569), ("TP2", 1.0460), ("TP3", 1.0315)],
            vol_min=0.001, vol_step=0.001,
        )
        self.assertEqual(legs, [("TP1", 1.0569, 0.006), ("TP2", 1.0460, 0.006), ("TP3", 1.0315, 0.006)])

    def test_split_0020_step_0001_remainder(self):
        legs = MT5Client.split_volume_for_targets(
            0.020, [("TP1", 1.1), ("TP2", 1.2), ("TP3", 1.3)],
            vol_min=0.001, vol_step=0.001,
        )
        self.assertEqual(legs, [("TP1", 1.1, 0.007), ("TP2", 1.2, 0.007), ("TP3", 1.3, 0.006)])
        self.assertAlmostEqual(sum(x[2] for x in legs), 0.020, places=6)

    def test_split_002_step_001_two_legs(self):
        legs = MT5Client.split_volume_for_targets(
            0.02, [("TP1", 1.1), ("TP2", 1.2), ("TP3", 1.3)],
            vol_min=0.01, vol_step=0.01,
        )
        self.assertEqual(legs, [("TP1", 1.1, 0.01), ("TP2", 1.2, 0.01)])

    def test_split_001_step_001_single_leg_tp2(self):
        legs = MT5Client.split_volume_for_targets(
            0.01, [("TP1", 1.1), ("TP2", 1.2), ("TP3", 1.3)],
            vol_min=0.01, vol_step=0.01,
        )
        self.assertEqual(legs, [("TP2", 1.2, 0.01)])

    def test_legacy_db_migration_adds_no_partial(self):
        leg_path = os.path.join(self.tmpdir.name, "legacy.db")
        conn = sqlite3.connect(leg_path)
        conn.execute(
            "CREATE TABLE mt5_trades (ticket INTEGER NOT NULL, login INTEGER NOT NULL DEFAULT 0, "
            "symbol TEXT, direction TEXT, entry REAL, sl REAL, tp1 REAL, tp2 REAL, "
            "initial_volume REAL, tp1_done INTEGER DEFAULT 0, created_at DATETIME, PRIMARY KEY (login, ticket))"
        )
        conn.execute(
            "INSERT INTO mt5_trades VALUES (101, 337358492, 'EUR/USD', 'buy', 1.1, 1.09, 1.11, 1.12, 0.01, 0, '2026-12-01')"
        )
        conn.commit()
        conn.close()

        db2 = DatabaseManager(leg_path)
        rows = db2.get_active_mt5_trades(login=337358492)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ticket"], 101)
        self.assertFalse(rows[0]["no_partial"])

    def test_no_partial_leg_skips_partial_close_moves_sl(self):
        client = MT5Client(self.db)
        self.db.add_mt5_trade(5001, "EUR/USD", "buy", 1.0500, 1.0450, 1.0550, 1.0650, 0.006, login=337358492, no_partial=True)
        pos = SimpleNamespace(ticket=5001, symbol="EURUSD", type=0, volume=0.006, price_open=1.0500, price_current=1.0555)
        info = SimpleNamespace(volume_min=0.001, volume_step=0.001)

        with patch.object(client, "ensure_connected", return_value=(True, "")), \
             patch.object(client, "connected_login", return_value=337358492), \
             patch.object(client, "close_position", return_value=(True, "ok")) as mock_close, \
             patch.object(client, "modify_sl_tp", return_value=(True, "ok")) as mock_mod, \
             patch.object(mt5_mod.mt5, "positions_get", return_value=[pos]), \
             patch.object(mt5_mod.mt5, "symbol_info", return_value=info):
            events = client.process_breakeven_and_partial()

        mock_close.assert_not_called()
        mock_mod.assert_called_once_with(5001, sl=1.0500)
        self.assertEqual(len(events), 1)
        self.assertIn("Split", events[0])

    def test_split_respects_max_pos_per_symbol_once_per_signal(self):
        client = MT5Client(self.db)
        info = SimpleNamespace(digits=5, volume_step=0.001, volume_min=0.001, volume_max=100.0,
                               trade_tick_size=0.00001, trade_tick_value=1.0, filling_mode=2,
                               point=0.00001, trade_stops_level=0)
        tick = SimpleNamespace(ask=1.06744, bid=1.06740)
        acc = SimpleNamespace(balance=700.0, equity=700.0)
        open_positions = []
        sent_orders = []

        def fake_open_trade(sym, direction, lot, sl, tp, comment="", risk_perc=None):
            tkt = 1000 + len(sent_orders) + 1
            sent_orders.append((tkt, lot, tp, comment))
            open_positions.append({"symbol": "EURUSD", "type": "SELL", "ticket": tkt})
            return {"ok": True, "ticket": tkt, "volume": lot, "price": 1.06740}

        with patch.object(client, "list_accounts", return_value=[]), \
             patch.object(client, "ensure_connected", return_value=(True, "")), \
             patch.object(client, "resolve_symbol", return_value="EURUSD"), \
             patch.object(client, "get_open_positions", side_effect=lambda: list(open_positions)), \
             patch.object(client, "open_trade", side_effect=fake_open_trade), \
             patch.object(mt5_mod.mt5, "symbol_info", return_value=info), \
             patch.object(mt5_mod.mt5, "symbol_info_tick", return_value=tick), \
             patch.object(mt5_mod.mt5, "account_info", return_value=acc), \
             patch.object(mt5_mod, "lot_sizing", _FakeLotSizing), \
             patch.object(mt5_mod, "risk_guard", _FakeRiskGuard):
            res1 = client.open_trade_split_all_accounts(
                "EUR/USD", "sell", None, 1.0751,
                [("TP1", 1.0569), ("TP2", 1.0460), ("TP3", 1.0315)],
                comment="Titan Auto", risk_perc=2.0, check_duplicates=True,
            )
            self.assertEqual(len(res1), 3)
            self.assertTrue(all(r["ok"] for r in res1))
            self.assertEqual([r["volume"] for r in res1], [0.006, 0.006, 0.006])

            # Second signal on the same symbol+direction MUST be blocked!
            res2 = client.open_trade_split_all_accounts(
                "EUR/USD", "sell", None, 1.0751,
                [("TP1", 1.0569), ("TP2", 1.0460), ("TP3", 1.0315)],
                comment="Titan Auto", risk_perc=2.0, check_duplicates=True,
            )
            self.assertEqual(len(res2), 1)
            self.assertFalse(res2[0]["ok"])
            self.assertIn("takroriy kirish bloklandi", res2[0]["error"])


# ───────────────────────── XM / haqiqiy savdo yo'li: tekshiruvlar ─────────────────────────

LOGIN = 337358492


def _info(step=0.001, vmin=0.001, stops=0):
    return SimpleNamespace(
        digits=5, volume_step=step, volume_min=vmin, volume_max=100.0,
        trade_tick_size=0.00001, trade_tick_value=1.0, filling_mode=2,
        point=0.00001, trade_stops_level=stops,
    )


class TestSplitRealPath(unittest.TestCase):
    """open_trade_split_all_accounts -> HAQIQIY open_trade (faqat MT5 va hisob qismlari soxta)."""

    def setUp(self):
        # utils.mt5_client could already be imported (mt5=None) by another test module
        _pin = patch.object(mt5_mod, "mt5", mock_mt5)
        _pin.start()
        self.addCleanup(_pin.stop)
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.tmpdir.name, "t.db"))
        self.db.set_setting("mt5_login", str(LOGIN))
        self.db.set_setting("mt5_max_pos_per_symbol", "0")
        self.db.set_setting("mt5_dollar_tp", "0")
        self.db.set_setting("mt5_dollar_sl", "0")
        self.client = MT5Client(self.db)
        self.sent = []

    def tearDown(self):
        self.tmpdir.cleanup()

    def _run(self, direction, bid, ask, sl, targets, info=None):
        info = info or _info()
        tick = SimpleNamespace(ask=ask, bid=bid)
        acc = SimpleNamespace(balance=700.0, equity=700.0)

        def fake_order_send(req):
            self.sent.append(dict(req))
            return SimpleNamespace(retcode=10009, order=2000 + len(self.sent), price=req["price"])

        ok_dd = (True, "OK", {})
        c = self.client
        with patch.object(c, "list_accounts", return_value=[]), \
             patch.object(c, "ensure_connected", return_value=(True, "")), \
             patch.object(c, "resolve_symbol", return_value="EURUSD"), \
             patch.object(c, "get_open_positions", return_value=[]), \
             patch.object(c, "check_daily_drawdown", return_value=ok_dd), \
             patch.object(c, "check_weekly_drawdown", return_value=ok_dd), \
             patch.object(c, "check_total_drawdown", return_value=ok_dd), \
             patch.object(c, "check_spread_ex", return_value=SimpleNamespace(ok=True, message="")), \
             patch.object(mt5_mod.mt5, "symbol_info", return_value=info), \
             patch.object(mt5_mod.mt5, "symbol_info_tick", return_value=tick), \
             patch.object(mt5_mod.mt5, "account_info", return_value=acc), \
             patch.object(mt5_mod.mt5, "positions_get", return_value=[]), \
             patch.object(mt5_mod.mt5, "order_send", side_effect=fake_order_send), \
             patch.object(mt5_mod, "lot_sizing", _FakeLotSizing), \
             patch.object(mt5_mod, "risk_guard", _FakeRiskGuard):
            return c.open_trade_split_all_accounts(
                "EUR/USD", direction, None, sl, targets, comment="Titan Auto", risk_perc=2.0,
            )

    SELL_TPS = [("TP1", 1.0569), ("TP2", 1.0460), ("TP3", 1.0315)]

    def test_normal_sell_signal_opens_three_sell_legs_with_signal_levels(self):
        res = self._run("sell", bid=1.0674, ask=1.06744, sl=1.0751, targets=self.SELL_TPS)
        self.assertEqual([r["ok"] for r in res], [True, True, True])
        self.assertEqual([q["type"] for q in self.sent], [mt5_mod.mt5.ORDER_TYPE_SELL] * 3)
        self.assertEqual([q["tp"] for q in self.sent], [1.0569, 1.0460, 1.0315])
        self.assertEqual({q["sl"] for q in self.sent}, {1.0751})
        self.assertEqual([q["volume"] for q in self.sent], [0.006, 0.006, 0.006])

    def test_normal_buy_signal_opens_buy_legs_at_ask(self):
        res = self._run("buy", bid=1.0600, ask=1.06004, sl=1.0550,
                        targets=[("TP1", 1.0650), ("TP2", 1.0700), ("TP3", 1.0800)])
        self.assertTrue(all(r["ok"] for r in res))
        self.assertEqual({q["type"] for q in self.sent}, {mt5_mod.mt5.ORDER_TYPE_BUY})
        self.assertEqual({q["price"] for q in self.sent}, {1.06004})

    def test_dollar_sl_is_sized_for_the_whole_signal_not_for_each_leg(self):
        """$-SL: butun signal zarari 1$ bo'lishi kerak; har leg uchun alohida 1$ (jami 3$) emas."""
        self.db.set_setting("mt5_dollar_sl", "1.0")
        res = self._run("sell", bid=1.0674, ask=1.06744, sl=1.0751, targets=self.SELL_TPS)
        self.assertTrue(all(r["ok"] for r in res))
        # 1$ / (tick_value 1.0 * 0.018 lot) * tick_size 0.00001 = 0.000556 -> SELL: 1.0674 + 0.000556
        for q in self.sent:
            self.assertAlmostEqual(q["sl"], 1.06796, places=5)

    def test_stale_signal_beyond_tp1_opens_nothing(self):
        res = self._run("sell", bid=1.0560, ask=1.0561, sl=1.0751, targets=self.SELL_TPS)
        self.assertEqual(len(res), 1)
        self.assertFalse(res[0]["ok"])
        self.assertIn("eskirgan", res[0]["error"])
        self.assertEqual(self.sent, [])

    def test_stop_loss_on_the_wrong_side_opens_nothing(self):
        res = self._run("sell", bid=1.0674, ask=1.06744, sl=1.0600, targets=self.SELL_TPS)
        self.assertFalse(res[0]["ok"])
        self.assertIn("Stop-Loss", res[0]["error"])
        self.assertEqual(self.sent, [])

    def test_missing_stop_loss_opens_nothing(self):
        for bad in (None, 0, float("nan")):
            self.sent.clear()
            res = self._run("sell", bid=1.0674, ask=1.06744, sl=bad, targets=self.SELL_TPS)
            self.assertFalse(res[0]["ok"], bad)
            self.assertIn("Stop-Loss", res[0]["error"])
            self.assertEqual(self.sent, [])

    def test_tp_inside_broker_stops_level_is_not_sent(self):
        # stops_level 100 pt = 0.00100: TP2 narxga 0.0006 yaqin -> brokerda "Invalid stops" bo'lardi
        targets = [("TP1", 1.0569), ("TP2", 1.0668), ("TP3", 1.0315)]
        res = self._run("sell", bid=1.0674, ask=1.06744, sl=1.0751, targets=targets, info=_info(stops=100))
        self.assertEqual([r["tp_label"] for r in res], ["TP1", "TP3"])
        self.assertEqual([q["tp"] for q in self.sent], [1.0569, 1.0315])
        self.assertAlmostEqual(sum(q["volume"] for q in self.sent), 0.018, places=6)

    def test_xm_step_001_three_lots_make_three_legs_and_two_lots_make_two(self):
        info = _info(step=0.01, vmin=0.01)
        with patch.object(_FakeLotSizing, "lot_for_risk", staticmethod(lambda *a, **k: (0.03, ""))):
            self._run("sell", 1.0674, 1.06744, 1.0751, self.SELL_TPS, info=info)
        self.assertEqual([q["volume"] for q in self.sent], [0.01, 0.01, 0.01])
        self.sent.clear()
        with patch.object(_FakeLotSizing, "lot_for_risk", staticmethod(lambda *a, **k: (0.02, ""))):
            self._run("sell", 1.0674, 1.06744, 1.0751, self.SELL_TPS, info=info)
        self.assertEqual([(q["tp"], q["volume"]) for q in self.sent], [(1.0569, 0.01), (1.0460, 0.01)])
        self.sent.clear()
        with patch.object(_FakeLotSizing, "lot_for_risk", staticmethod(lambda *a, **k: (0.01, ""))):
            self._run("sell", 1.0674, 1.06744, 1.0751, self.SELL_TPS, info=info)
        self.assertEqual([(q["tp"], q["volume"]) for q in self.sent], [(1.0460, 0.01)])


class TestMonitorHardening(unittest.TestCase):
    def setUp(self):
        # utils.mt5_client could already be imported (mt5=None) by another test module
        _pin = patch.object(mt5_mod, "mt5", mock_mt5)
        _pin.start()
        self.addCleanup(_pin.stop)
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.tmpdir.name, "m.db"))
        self.db.set_setting("mt5_login", str(LOGIN))
        self.client = MT5Client(self.db)
        self.db.add_mt5_trade(5002, "EUR/USD", "buy", 1.0500, 1.0450, 1.0550, 1.0650, 0.006,
                              login=LOGIN, no_partial=True)

    def tearDown(self):
        self.tmpdir.cleanup()

    def _cycle(self, positions, modify):
        info = SimpleNamespace(volume_min=0.001, volume_step=0.001)
        with patch.object(self.client, "ensure_connected", return_value=(True, "")), \
             patch.object(self.client, "connected_login", return_value=LOGIN), \
             patch.object(self.client, "close_position", return_value=(True, "ok")), \
             patch.object(self.client, "modify_sl_tp", side_effect=modify) as mod, \
             patch.object(mt5_mod.mt5, "positions_get", return_value=positions), \
             patch.object(mt5_mod.mt5, "symbol_info", return_value=info):
            events = self.client.process_breakeven_and_partial()
        return events, mod

    @staticmethod
    def _pos(price=1.0555, sl=None):
        d = dict(ticket=5002, symbol="EURUSD", type=0, volume=0.006, price_open=1.0500, price_current=price)
        if sl is not None:
            d["sl"] = sl
        return SimpleNamespace(**d)

    def _tracked(self):
        return self.db.get_active_mt5_trades(login=LOGIN)

    def test_unreadable_positions_do_not_wipe_tracking(self):
        events, mod = self._cycle(None, [(True, "ok")])
        self.assertEqual(events, [])
        self.assertEqual(len(self._tracked()), 1)
        mod.assert_not_called()

    def test_closed_position_is_still_removed_from_tracking(self):
        events, _ = self._cycle([], [(True, "ok")])
        self.assertEqual(self._tracked(), [])

    def test_failed_breakeven_on_split_leg_is_retried_until_it_works(self):
        ev1, _ = self._cycle([self._pos()], [(False, "Trade disabled")])
        self.assertEqual(len(ev1), 1)
        self.assertIn("qayta uriniladi", ev1[0])
        self.assertFalse(self._tracked()[0]["tp1_done"])

        ev2, mod2 = self._cycle([self._pos()], [(True, "ok")])
        mod2.assert_called_once_with(5002, sl=1.0500)
        self.assertEqual(len(ev2), 1)
        self.assertTrue(self._tracked()[0]["tp1_done"])

        ev3, mod3 = self._cycle([self._pos()], [(True, "ok")])
        self.assertEqual(ev3, [])
        mod3.assert_not_called()

    def test_repeated_breakeven_failures_do_not_spam_telegram(self):
        counts = [len(self._cycle([self._pos()], [(False, "Trade disabled")])[0]) for _ in range(3)]
        self.assertEqual(counts, [1, 0, 0])
        self.assertFalse(self._tracked()[0]["tp1_done"])

    def test_breakeven_never_worsens_a_better_stop(self):
        events, mod = self._cycle([self._pos(sl=1.0520)], [(True, "ok")])
        mod.assert_not_called()
        self.assertTrue(self._tracked()[0]["tp1_done"])
        self.assertEqual(len(events), 1)

    def test_no_changes_reply_counts_as_done(self):
        _, _ = self._cycle([self._pos()], [(False, "SL/TP o'zgartirishda xato: No changes")])
        self.assertTrue(self._tracked()[0]["tp1_done"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
