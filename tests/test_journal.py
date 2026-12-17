"""Savdo jurnali (kitob: barcha savdolarni yozib boring; SL bo'lsa sababini yozing)."""

import csv

import pytest

from utils.database import DatabaseManager
from utils.journal import build_rows, export_csv, summarize


@pytest.fixture
def db(tmp_path):
    return DatabaseManager(str(tmp_path / "j.db"))


def add(
    db,
    time,
    symbol="EUR/USD",
    direction="BUY",
    entry=1.1,
    sl=1.09,
    tp1=1.115,
    quality=80,
    reason="SMC Pullback",
    h=None,
):
    db.add_signal(
        time, symbol, direction, entry, sl, tp1, quality, reason, sig_hash=h or time
    )


class TestDatabaseJournal:
    def test_returns_signals_oldest_first_with_all_fields(self, db):
        add(db, "2999-01-01 08:00", h="a")
        add(db, "2999-01-01 09:00", symbol="BTC/USDT", h="b")
        rows = db.get_signal_journal(days=100000)
        assert [r["symbol"] for r in rows] == ["EUR/USD", "BTC/USDT"]
        first = rows[0]
        for key in (
            "id",
            "time",
            "symbol",
            "direction",
            "entry",
            "sl",
            "tp1",
            "quality",
            "reason",
            "result",
            "realized_pnl",
        ):
            assert key in first
        assert first["result"] == "PENDING"

    def test_old_signals_are_excluded_by_days(self, db):
        add(db, "2020-01-01 08:00", h="old")
        add(db, "2999-01-01 08:00", h="new")
        rows = db.get_signal_journal(days=30)
        assert [r["time"] for r in rows] == ["2999-01-01 08:00"]

    def test_results_and_r_are_included(self, db):
        add(db, "2999-01-01 08:00", h="a")
        db.mark_signal_result("a", "tp")
        row = db.get_signal_journal(days=100000)[0]
        assert row["result"].startswith("WIN") and row["realized_pnl"] == pytest.approx(
            1.5, abs=0.01
        )


class TestBuildRows:
    def entry(self, **over):
        base = {
            "id": 1,
            "time": "2026-01-14 06:30",
            "symbol": "EUR/USD",
            "direction": "BUY",
            "entry": 1.1,
            "sl": 1.09,
            "tp1": 1.115,
            "quality": 80,
            "reason": "SMC Pullback",
            "result": "LOSS",
            "realized_pnl": -1.0,
        }
        base.update(over)
        return base

    def test_columns_and_session_label(self):
        row = build_rows([self.entry()], {})[0]
        assert (
            row["Simvol"] == "EUR/USD" and row["Natija"] == "LOSS" and row["R"] == -1.0
        )
        assert row["Sessiya"] == "London killzone"  # 06:30 UTC = 11:30 UZT
        assert row["Soat (UZT)"] == "11:30"
        assert row["Izoh"] == ""  # trader o'zi to'ldiradi

    def test_outside_killzone_label(self):
        row = build_rows([self.entry(time="2026-01-14 02:00")], {})[0]
        assert row["Sessiya"] == "Osiyo sessiyasi"  # 07:00 UZT

    def test_bad_time_does_not_crash(self):
        row = build_rows([self.entry(time="kecha")], {})[0]
        assert row["Sessiya"] == "" and row["Soat (UZT)"] == ""

    @pytest.mark.parametrize("evil", ['=HYPERLINK("x")', "+cmd", "-2+3", "@SUM(A1)"])
    def test_spreadsheet_formula_injection_is_neutralised(self, evil):
        row = build_rows([self.entry(reason=evil)], {})[0]
        assert row["Asos"].startswith("'")

    def test_garbage_rows_are_skipped(self):
        assert build_rows([None, "x", 5, {}], {}) == [build_rows([{}], {})[0]]


class TestSummaryAndCsv:
    def rows(self):
        e = TestBuildRows().entry
        return build_rows(
            [
                e(result="WIN (TP1)", realized_pnl=1.5),
                e(result="LOSS", realized_pnl=-1.0, time="2026-01-14 02:00"),
                e(result="LOSS (SL)", realized_pnl=-1.0),
                e(result="PENDING", realized_pnl=0.0),
                e(result="SKIP", realized_pnl=0.0),
            ],
            {},
        )

    def test_summary_counts_and_totals(self):
        s = summarize(self.rows())
        assert (s["total"], s["wins"], s["losses"], s["pending"], s["skipped"]) == (
            5,
            1,
            2,
            1,
            1,
        )
        assert s["total_r"] == pytest.approx(-0.5)
        assert s["winrate"] == pytest.approx(33.3, abs=0.1)

    def test_summary_splits_killzone_from_the_rest(self):
        s = summarize(self.rows())
        assert s["killzone"]["losses"] == 1 and s["killzone"]["wins"] == 1
        assert s["outside"]["losses"] == 1

    def test_empty_summary(self):
        s = summarize([])
        assert s["total"] == 0 and s["winrate"] == 0.0

    def test_csv_roundtrip_in_utf8_with_bom(self, tmp_path):
        path = tmp_path / "j.csv"
        export_csv(str(path), self.rows())
        raw = path.read_bytes()
        assert raw.startswith(b"\xef\xbb\xbf")
        with open(path, newline="", encoding="utf-8-sig") as fh:
            data = list(csv.DictReader(fh))
        assert len(data) == 5 and "Izoh" in data[0] and data[0]["Simvol"] == "EUR/USD"

    def test_csv_with_no_rows_still_has_a_header(self, tmp_path):
        path = tmp_path / "e.csv"
        export_csv(str(path), [])
        assert "Simvol" in path.read_text(encoding="utf-8-sig")


class TestCli:
    def test_main_writes_csv_and_prints_a_summary(self, db, tmp_path):
        from utils.journal import main

        add(db, "2999-01-01 06:30", h="a")
        add(db, "2999-01-01 08:00", h="b")
        db.mark_signal_result("a", "sl")
        out = tmp_path / "x.csv"
        lines = []
        code = main(["--days", "36500", "--out", str(out)], db, {}, out=lines.append)
        assert code == 0 and out.exists()
        text = "\n".join(lines)
        assert "Jami: 2" in text and "Zarar: 1" in text and str(out) in text
        assert "jurnal" in text.lower()

    def test_main_with_empty_database_still_works(self, db, tmp_path):
        from utils.journal import main

        out = tmp_path / "e.csv"
        assert main(["--out", str(out)], db, {}, out=lambda *_: None) == 0
        assert out.exists()

    @pytest.mark.parametrize(
        "bad", [["--days", "0"], ["--days", "ko'p"], ["--days", "-3"], ["--nima"]]
    )
    def test_bad_arguments_return_2_without_traceback(self, db, bad):
        from utils.journal import main

        assert main(bad, db, {}, out=lambda *_: None) == 2

    def test_default_output_goes_to_logs_folder(self, db, tmp_path, monkeypatch):
        from utils.journal import main

        monkeypatch.chdir(tmp_path)
        assert main([], db, {}, out=lambda *_: None) == 0
        files = list((tmp_path / "logs").glob("journal_*.csv"))
        assert len(files) == 1
