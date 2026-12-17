"""utils/database.py: statistika yaxlitligi (R qiymati, ikki marta hisoblash,
natija nomlari) va ulanishlarni yopish."""

import pytest

from utils.database import DatabaseManager


@pytest.fixture
def db(tmp_path):
    return DatabaseManager(str(tmp_path / "t.db"))


def add(db, h="h1", direction="BUY", entry=100.0, sl=90.0, tp1=115.0):
    db.add_signal(
        "2026-12-10 10:00", "EUR/USD", direction, entry, sl, tp1, 80, "t", sig_hash=h
    )


def row(db, h="h1"):
    return db._execute_query(
        "SELECT result, realized_pnl FROM signals WHERE sig_hash = ?",
        (h,),
        is_fetch=True,
    )[0]


def sid(db):
    return db.get_pending_signals()[0][0]


# ── haqiqiy R ─────────────────────────────────────────────────────────────────
def test_tp_button_records_the_real_tp1_multiple_not_a_constant(db):
    add(db)  # risk 10, foyda 15 -> 1.5R
    assert db.mark_signal_result("h1", "tp") is True
    assert row(db) == ("WIN", 1.5)
    assert db.get_history()[0]["r"] == 1.5


def test_sell_tp_multiple(db):
    add(db, direction="SELL", entry=100.0, sl=110.0, tp1=80.0)  # 20/10 = 2.0R
    db.mark_signal_result("h1", "tp")
    assert row(db) == ("WIN", 2.0)


def test_sl_button_is_minus_one_r(db):
    add(db)
    db.mark_signal_result("h1", "sl")
    assert row(db) == ("LOSS", -1.0)


def test_missing_levels_fall_back_to_the_legacy_two_r(db):
    db.add_signal(
        "2026-12-10 10:00", "X", "BUY", 100.0, None, None, 80, "t", sig_hash="h1"
    )
    db.mark_signal_result("h1", "tp")
    assert row(db) == ("WIN", 2.0)


def test_skip_has_zero_r(db):
    add(db)
    db.mark_signal_result("h1", "skip")
    assert row(db) == ("SKIP", 0.0)


# ── ikki marta bosish ─────────────────────────────────────────────────────────
def test_second_press_is_ignored_and_history_is_not_doubled(db):
    add(db)
    assert db.mark_signal_result("h1", "tp") is True
    assert db.mark_signal_result("h1", "tp") is False
    assert db.mark_signal_result("h1", "sl") is False
    assert row(db) == ("WIN", 1.5)
    assert len(db.get_history()) == 1
    assert db.get_stats()["total"] == 1


def test_button_after_automatic_result_is_ignored(db):
    add(db)
    db.update_signal_result(sid(db), "WIN (TP1)")
    assert db.mark_signal_result("h1", "sl") is False
    assert row(db)[0] == "WIN (TP1)"
    assert db.get_history() == []


def test_unknown_hash_returns_false(db):
    assert db.mark_signal_result("nope", "tp") is False


# ── avtomatik natija ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "label, expected",
    [("WIN (TP1)", 1.5), ("LOSS (SL)", -1.0), ("IGNORED (OLD)", 0.0)],
)
def test_update_signal_result_records_r(db, label, expected):
    add(db)
    db.update_signal_result(sid(db), label)
    assert row(db) == (label, expected)


def test_period_pnl_counts_every_result_variant(db):
    add(db, "a")
    add(db, "b")
    add(db, "c")
    ids = [r[0] for r in db.get_pending_signals()]
    db.update_signal_result(ids[0], "WIN (TP1)")
    db.update_signal_result(ids[1], "LOSS (SL)")
    db.mark_signal_result("c", "tp")
    pnl = db.get_period_pnl(days=1)
    assert (pnl["tp"], pnl["sl"], pnl["total"]) == (2, 1, 3)
    assert pnl["total_r"] == pytest.approx(1.5 - 1.0 + 1.5)
    assert pnl["winrate"] == pytest.approx(66.7, abs=0.1)


# ── ulanishlar ────────────────────────────────────────────────────────────────
class TrackedConn:
    def __init__(self, real):
        self.real, self.closed = real, False

    def cursor(self):
        return self.real.cursor()

    def commit(self):
        self.real.commit()

    def close(self):
        self.closed = True
        self.real.close()


def test_connection_is_closed_even_when_the_query_fails(db, monkeypatch):
    opened = []
    original = db._get_conn

    def tracked():
        conn = TrackedConn(original())
        opened.append(conn)
        return conn

    monkeypatch.setattr(db, "_get_conn", tracked)
    assert db._execute_query("SELECT * FROM no_such_table", is_fetch=True) is None
    assert opened and all(c.closed for c in opened)


def test_database_path_without_a_directory_works(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db = DatabaseManager("plain.db")
    db.add_signal("t", "X", "BUY", 1.0, 0.5, 2.0, 80, "r")
    assert len(db.get_pending_signals()) == 1
