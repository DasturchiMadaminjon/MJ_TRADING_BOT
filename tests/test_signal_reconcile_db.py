"""DB qatlami: MT5 natijasini signalga yozish (bir marta, to'g'ri R bilan)."""

import pytest

from utils.database import DatabaseManager


@pytest.fixture
def db(tmp_path):
    return DatabaseManager(str(tmp_path / "t.db"))


def add(db, h="h1", symbol="EUR/USD", direction="SELL", entry=1.0678, sl=1.0745, tp1=1.0610):
    db.add_signal("2026-12-17 06:56", symbol, direction, entry, sl, tp1, 75, "t", sig_hash=h)


def test_pending_full_returns_dicts_with_utc_epoch(db):
    add(db)
    (s,) = db.get_pending_signals_full()
    assert s["symbol"] == "EUR/USD" and s["direction"] == "SELL"
    assert s["sl"] == pytest.approx(1.0745)
    assert isinstance(s["ts"], float) and s["ts"] > 0


def test_legacy_pending_tuple_shape_is_unchanged(db):
    add(db)
    (row,) = db.get_pending_signals()
    assert len(row) == 7  # (id, symbol, direction, entry, sl, tp1, timestamp)


def test_finalize_marks_result_r_and_ticket_once(db):
    add(db)
    sid = db.get_pending_signals_full()[0]["id"]
    assert db.finalize_signal_from_mt5(sid, "LOSS (MT5)", -0.33, 501) is True
    row = db._execute_query(
        "SELECT result, realized_pnl, mt5_ticket FROM signals WHERE id=?", (sid,),
        is_fetch=True)[0]
    assert row == ("LOSS (MT5)", -0.33, 501)
    # ikkinchi chaqiruv: allaqachon yopilgan -> False, tarix ikki marta yozilmaydi
    assert db.finalize_signal_from_mt5(sid, "WIN (MT5)", 1.0, 502) is False
    assert len(db.get_history()) == 1
    assert db.get_pending_signals_full() == []


def test_finalized_trade_counts_in_stats_and_period_pnl(db):
    add(db)
    sid = db.get_pending_signals_full()[0]["id"]
    db.finalize_signal_from_mt5(sid, "LOSS (MT5)", -0.33, 501)
    st = db.get_stats(limit=100)
    assert (st["tp"], st["sl"], st["total"]) == (0, 1, 1)
    assert st["profit"] == pytest.approx(-0.33)
    p = db.get_period_pnl(days=7)
    assert p["sl"] == 1 and p["total_r"] == pytest.approx(-0.33)


def test_claimed_tickets_exclude_already_linked_positions(db):
    add(db, h="a")
    add(db, h="b")
    first = db.get_pending_signals_full()[0]["id"]
    db.finalize_signal_from_mt5(first, "WIN (MT5)", 1.2, 777)
    assert db.get_claimed_mt5_tickets() == {777}


def test_migration_is_idempotent(tmp_path):
    p = str(tmp_path / "m.db")
    DatabaseManager(p)
    DatabaseManager(p)  # ikkinchi ishga tushirish "duplicate column" bilan yiqilmasin


def test_stats_report_pending_signals_even_when_nothing_is_closed(db):
    add(db, h="a")
    add(db, h="b", symbol="USD/CHF")
    st = db.get_stats(limit=100)
    assert (st["total"], st["total_signals"], st["pending"]) == (0, 2, 2)
    sid = db.get_pending_signals_full()[0]["id"]
    db.finalize_signal_from_mt5(sid, "LOSS (MT5)", -0.74, 1165375208)
    assert db.get_stats(limit=100)["pending"] == 1
