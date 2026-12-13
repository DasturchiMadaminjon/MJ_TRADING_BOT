"""utils/backtest_r.py: halol R-asosli backtest (win-rate emas, foyda ehtimoli uchun).

Eski skriptning kamchiliklari: R ham, RR ham hisoblanmasdi; timeout "g'alaba" sanalardi;
100 signalda to'xtardi; ketma-ket shamlarda bir xil setup qayta sanalardi; xarajat ham,
HTF ham yo'q edi. Bu yerda: SL birinchi qoida (jurnal bilan bir xil), timeout alohida
(mark-to-market R), bir vaqtda bitta savdo, xarajat R birligida, HTF faqat YOPILGAN
shamlar (look-ahead yo'q), natija ikki yarimga bo'linib barqarorligi tekshiriladi.
"""

import math
import random
from typing import Any, List, Optional, Tuple

import numpy as np
import pandas as pd
import pytest

from utils import backtest_r as bt
from utils import outcome
from utils import profit_probability as pp

BAR = pd.Timedelta(minutes=15)


def make_df(
    rows: List[Tuple[float, float, float, float]], start: str = "2026-01-05"
) -> Any:
    """rows: (open, high, low, close); 15 daqiqalik UTC indeks."""
    idx = pd.date_range(start, periods=len(rows), freq="15min", tz="UTC")
    return pd.DataFrame(
        rows, index=idx, columns=["open", "high", "low", "close"]
    ).assign(volume=1.0)


def flat(n: int, price: float = 100.0) -> List[Tuple[float, float, float, float]]:
    return [(price, price + 0.2, price - 0.2, price)] * n


class Sig:
    """generate_signal natijasiga o'xshash minimal obyekt."""

    def __init__(
        self,
        direction: str = "buy",
        entry: float = 100.0,
        sl: float = 99.0,
        tp1: float = 101.5,
        quality: float = 80.0,
    ) -> None:
        self.direction = direction
        self.entry = entry
        self.sl = sl
        self.tp1 = tp1
        self.quality = quality


# ---------------------------------------------------------------- resolve_trade
class TestResolveTrade:
    def test_buy_take_profit_first(self) -> None:
        fut = make_df(
            [
                (100, 100.5, 99.8, 100.2),
                (100.2, 101.2, 100.1, 101.0),
                (101, 102, 100, 101),
            ]
        )
        assert bt.resolve_trade("buy", 99.0, 101.0, fut, 3) == ("TP", 101.0, 2)

    def test_buy_stop_loss(self) -> None:
        fut = make_df([(100, 100.4, 98.9, 99.2), (99, 101.5, 99, 101)])
        assert bt.resolve_trade("buy", 99.0, 101.0, fut, 2) == ("SL", 99.0, 1)

    def test_same_bar_touch_is_a_loss(self) -> None:
        fut = make_df([(100, 101.5, 98.5, 100)])
        assert bt.resolve_trade("buy", 99.0, 101.0, fut, 1) == ("SL", 99.0, 1)
        assert bt.resolve_trade("sell", 101.0, 99.0, fut, 1) == ("SL", 101.0, 1)

    def test_sell_take_profit_and_stop(self) -> None:
        tp = make_df(
            [(100, 100.3, 99.5, 99.8), (99.8, 100, 98.9, 99.0), (99, 99.5, 98, 98)]
        )
        assert bt.resolve_trade("sell", 101.0, 99.0, tp, 3) == ("TP", 99.0, 2)
        sl = make_df([(100, 101.2, 99.9, 101.0), (101, 101.5, 98, 98)])
        assert bt.resolve_trade("sell", 101.0, 99.0, sl, 2) == ("SL", 101.0, 1)

    def test_timeout_exits_at_the_last_allowed_close(self) -> None:
        fut = make_df(
            [
                (100, 100.4, 99.6, 100.1),
                (100.1, 100.5, 99.7, 100.3),
                (100.3, 100.6, 99.8, 100.4),
            ]
        )
        assert bt.resolve_trade("buy", 99.0, 101.0, fut, 3) == ("TIMEOUT", 100.4, 3)

    def test_bars_after_the_horizon_are_ignored(self) -> None:
        fut = make_df(
            [
                (100, 100.4, 99.6, 100.1),
                (100, 100.4, 99.6, 100.2),
                (100, 102, 99.6, 101),
            ]
        )
        assert bt.resolve_trade("buy", 99.0, 101.0, fut, 2) == ("TIMEOUT", 100.2, 2)

    def test_unresolved_with_too_little_data_is_unfinished(self) -> None:
        fut = make_df([(100, 100.4, 99.6, 100.1), (100, 100.4, 99.6, 100.2)])
        assert bt.resolve_trade("buy", 99.0, 101.0, fut, 3) is None

    def test_resolved_early_is_fine_even_with_little_data(self) -> None:
        fut = make_df([(100, 101.5, 99.8, 101.2)])
        assert bt.resolve_trade("buy", 99.0, 101.0, fut, 5) == ("TP", 101.0, 1)

    def test_matches_the_live_journal_rule_on_random_paths(self) -> None:
        rnd = random.Random(3)
        for _ in range(300):
            side = rnd.choice(["buy", "sell"])
            price = 100.0
            rows = []
            for _ in range(8):
                step = rnd.uniform(-0.6, 0.6)
                o = price
                c = price + step
                h = max(o, c) + rnd.uniform(0, 0.5)
                low = min(o, c) - rnd.uniform(0, 0.5)
                rows.append((o, h, low, c))
                price = c
            fut = make_df(rows)
            sl, tp = (99.0, 101.0) if side == "buy" else (101.0, 99.0)
            mine = bt.resolve_trade(side, sl, tp, fut, 8)
            theirs = outcome.resolve_exit(side, sl, tp, fut)
            assert mine is not None
            if theirs is None:
                assert mine[0] == "TIMEOUT"
            else:
                assert mine[0] == ("TP" if theirs[0] == "WIN" else "SL")
                assert mine[1] == theirs[1]


# ---------------------------------------------------------------------- Trade R
def trade(kind: str = "TP", **over: Any) -> Any:
    base = dict(
        symbol="X",
        direction="buy",
        signal_time=pd.Timestamp("2026-01-05", tz="UTC"),
        entry=100.0,
        sl=99.0,
        tp1=101.5,
        quality=80.0,
        kind=kind,
        exit_price=101.5,
        bars_held=3,
    )
    base.update(over)
    return bt.make_trade(**base)


class TestTradeR:
    def test_take_profit_is_plus_rr_and_stop_is_minus_one(self) -> None:
        assert trade("TP").r_gross == pytest.approx(1.5)
        assert trade("SL", exit_price=99.0).r_gross == pytest.approx(-1.0)

    def test_sell_signs_are_mirrored(self) -> None:
        t = trade("TP", direction="sell", sl=101.0, tp1=98.5, exit_price=98.5)
        assert t.r_gross == pytest.approx(1.5)

    def test_timeout_is_marked_to_market_not_counted_as_a_win(self) -> None:
        small_gain = trade("TIMEOUT", exit_price=100.1)
        assert small_gain.r_gross == pytest.approx(0.1)
        loss = trade("TIMEOUT", exit_price=99.5)
        assert loss.r_gross == pytest.approx(-0.5)

    def test_cost_is_converted_to_r_by_the_stop_distance(self) -> None:
        t = trade("TP")  # risk = 1% of price
        assert t.cost_r(10.0) == pytest.approx(0.1)
        assert t.r_net(10.0) == pytest.approx(1.4)
        assert t.r_net(0.0) == pytest.approx(t.r_gross)

    def test_wider_stop_means_cheaper_costs_in_r(self) -> None:
        tight = trade("TP", sl=99.5, tp1=100.75, exit_price=100.75)
        wide = trade("TP", sl=98.0, tp1=103.0, exit_price=103.0)
        assert tight.cost_r(10.0) > wide.cost_r(10.0)

    def test_negative_cost_is_rejected(self) -> None:
        with pytest.raises(ValueError):
            trade("TP").cost_r(-1.0)


# ------------------------------------------------------------------ HTF slicing
class TestHtfSlicer:
    def htf(self) -> Any:
        idx = pd.date_range("2026-01-05 00:00", periods=6, freq="4h", tz="UTC")
        return pd.DataFrame(
            {"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 1.0},
            index=idx,
        )

    def test_only_closed_bars_are_visible(self) -> None:
        sl = bt.make_htf_slicer(self.htf(), tail=250)
        at = pd.Timestamp("2026-01-05 08:00", tz="UTC")  # 00:00 va 04:00 yopildi
        got = sl(at)
        assert got is not None
        assert list(got.index) == list(self.htf().index[:2])
        before = sl(pd.Timestamp("2026-01-05 07:59", tz="UTC"))
        assert before is not None and len(before) == 1

    def test_none_when_nothing_is_closed_yet(self) -> None:
        sl = bt.make_htf_slicer(self.htf(), tail=250)
        assert sl(pd.Timestamp("2026-01-05 03:59", tz="UTC")) is None

    def test_tail_limits_the_rows(self) -> None:
        sl = bt.make_htf_slicer(self.htf(), tail=2)
        got = sl(pd.Timestamp("2026-01-06 00:00", tz="UTC"))
        assert got is not None
        assert len(got) == 2 and got.index[-1] == self.htf().index[-1]

    def test_missing_htf_gives_none(self) -> None:
        assert bt.make_htf_slicer(None)(pd.Timestamp("2026-01-05", tz="UTC")) is None


# -------------------------------------------------------------- collect_trades
class Recorder:
    """Berilgan chaqiruv raqamlarida signal qaytaradi va oynalarni yodda tutadi."""

    def __init__(self, fire_on: List[int], sig: Optional[Sig] = None) -> None:
        self.fire_on = fire_on
        self.sig = sig or Sig()
        self.windows: List[Any] = []
        self.htfs: List[Any] = []

    def __call__(self, window: Any, symbol: str, htf: Any) -> Optional[Sig]:
        n = len(self.windows)
        self.windows.append(window)
        self.htfs.append(htf)
        return self.sig if n in self.fire_on else None


def tp_path(n_before: int, n_after_tp: int = 4) -> Any:
    """Signaldan keyin 2-shamda TP (101.5) uriladigan narx yo'li."""
    rows = flat(n_before)
    rows += [(100, 100.5, 99.8, 100.2), (100.2, 101.8, 100.1, 101.6)]
    rows += flat(n_after_tp)
    return make_df(rows)


class TestCollectTrades:
    def test_window_is_exactly_the_last_n_bars_before_the_signal(self) -> None:
        df = tp_path(20)
        rec = Recorder(fire_on=[0])
        res = bt.collect_trades(df, "X", rec, window=10, max_hold=3)
        assert len(res.trades) == 1
        assert all(len(w) == 10 for w in rec.windows)
        assert rec.windows[0].index[0] == df.index[0]
        assert rec.windows[0].index[-1] == df.index[9]

    def test_signal_time_is_the_close_of_the_signal_bar(self) -> None:
        df = tp_path(20)
        res = bt.collect_trades(df, "X", Recorder([0]), window=10, max_hold=3)
        assert res.trades[0].signal_time == df.index[9] + BAR

    def test_no_look_ahead_into_the_trade_outcome(self) -> None:
        df = tp_path(20)
        rec = Recorder([0])
        bt.collect_trades(df, "X", rec, window=10, max_hold=3)
        assert (
            rec.windows[0]["high"].max() < 100.5
        )  # signaldan keyingi shamlar ko'rinmaydi

    def test_one_trade_at_a_time_next_scan_starts_after_the_exit(self) -> None:
        df = make_df(
            flat(10) + [(100, 100.4, 99.8, 100.1), (100, 101.8, 99.9, 101.6)] + flat(10)
        )
        rec = Recorder(fire_on=[0, 1, 2])
        res = bt.collect_trades(df, "X", rec, window=10, max_hold=3)
        # 1-chaqiruv: oyna 0..9 -> signal -> TP 2-shamda (indeks 11); keyingi oyna 2..11
        assert len(rec.windows) >= 2
        assert rec.windows[1].index[-1] == df.index[11]
        assert res.trades[0].bars_held == 2

    def test_cooldown_bars_postpone_the_next_scan(self) -> None:
        df = make_df(
            flat(10) + [(100, 100.4, 99.8, 100.1), (100, 101.8, 99.9, 101.6)] + flat(10)
        )
        rec = Recorder(fire_on=[0])
        bt.collect_trades(df, "X", rec, window=10, max_hold=3, cooldown_bars=3)
        assert rec.windows[1].index[-1] == df.index[14]

    def test_low_quality_signals_are_counted_but_not_traded(self) -> None:
        df = tp_path(20)
        rec = Recorder([0], Sig(quality=60.0))
        res = bt.collect_trades(df, "X", rec, window=10, max_hold=3, min_quality=75.0)
        assert res.trades == [] and res.below_quality >= 1

    def test_invalid_levels_are_skipped(self) -> None:
        df = tp_path(20)
        bad = Sig(direction="buy", entry=100.0, sl=101.0, tp1=102.0)
        res = bt.collect_trades(df, "X", Recorder([0], bad), window=10, max_hold=3)
        assert res.trades == [] and res.invalid == 1
        flat_sl = Sig(direction="sell", entry=100.0, sl=100.0, tp1=99.0)
        res2 = bt.collect_trades(df, "X", Recorder([0], flat_sl), window=10, max_hold=3)
        assert res2.invalid == 1

    def test_valid_sell_signal_is_traded_and_scored(self) -> None:
        rows = flat(10) + [
            (100, 100.3, 99.5, 99.8),
            (99.8, 100.0, 98.2, 98.4),
        ]
        df = make_df(rows + flat(4, 98.4))
        sig = Sig(direction="sell", entry=100.0, sl=101.0, tp1=98.5)
        res = bt.collect_trades(df, "X", Recorder([0], sig), window=10, max_hold=3)
        assert res.invalid == 0 and len(res.trades) == 1
        got = res.trades[0]
        assert (got.direction, got.kind, got.bars_held) == ("sell", "TP", 2)
        assert got.r_gross == pytest.approx(1.5)

    def test_open_trade_at_the_end_of_data_is_counted_once(self) -> None:
        df = make_df(flat(12))
        always = Recorder(list(range(1000)))
        res = bt.collect_trades(df, "X", always, window=10, max_hold=5)
        assert res.unfinished == 1 and res.scanned == 1 and res.trades == []

    def test_unfinished_trade_at_the_end_of_data_is_dropped(self) -> None:
        df = make_df(flat(12))
        res = bt.collect_trades(df, "X", Recorder([0]), window=10, max_hold=5)
        assert res.trades == [] and res.unfinished == 1

    def test_too_short_data_gives_an_empty_result(self) -> None:
        res = bt.collect_trades(
            make_df(flat(5)), "X", Recorder([0]), window=10, max_hold=3
        )
        assert res.trades == [] and res.scanned == 0

    def test_htf_context_contains_only_closed_bars(self) -> None:
        df = tp_path(40)
        idx = pd.date_range(df.index[0].floor("4h"), periods=6, freq="4h", tz="UTC")
        htf = pd.DataFrame(
            {"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 1.0},
            index=idx,
        )
        rec = Recorder([0])
        bt.collect_trades(df, "X", rec, htf_df=htf, window=10, max_hold=3)
        for w, h in zip(rec.windows, rec.htfs):
            if h is not None:
                t_close = w.index[-1] + BAR
                assert (h.index + pd.Timedelta(hours=4)).max() <= t_close

    def test_unsorted_or_duplicate_index_is_rejected(self) -> None:
        df = tp_path(20)
        with pytest.raises(ValueError):
            bt.collect_trades(df.iloc[::-1], "X", Recorder([0]), window=10, max_hold=3)


# ------------------------------------------------------- split + summarize
def many_trades(r_values: List[float]) -> List[Any]:
    out = []
    t0 = pd.Timestamp("2026-01-05", tz="UTC")
    for i, r in enumerate(r_values):
        if r >= 1.5:
            out.append(trade("TP", signal_time=t0 + i * BAR))
        elif r <= -1.0:
            out.append(trade("SL", exit_price=99.0, signal_time=t0 + i * BAR))
        else:
            out.append(trade("TIMEOUT", exit_price=100.0 + r, signal_time=t0 + i * BAR))
    return out


class TestSplit:
    def test_sorted_by_time_and_split_by_fraction(self) -> None:
        ts = many_trades([1.5, -1.0, 1.5, -1.0, 1.5])
        shuffled = [ts[3], ts[0], ts[4], ts[1], ts[2]]
        first, second = bt.split_chronological(shuffled, 0.6)
        assert [t.signal_time for t in first] == sorted(t.signal_time for t in first)
        assert len(first) == 3 and len(second) == 2
        assert max(t.signal_time for t in first) < min(t.signal_time for t in second)

    def test_bad_fraction_raises(self) -> None:
        for frac in (0.0, 1.0, -0.2, 1.5):
            with pytest.raises(ValueError):
                bt.split_chronological([], frac)


class TestSummarize:
    def test_counts_and_expectancy(self) -> None:
        ts = many_trades([1.5, 1.5, -1.0, -1.0, 0.5])
        s = bt.summarize(ts, cost_bps=0.0, seed=1)
        assert s["n"] == 5
        assert s["kinds"] == {"TP": 2, "SL": 2, "TIMEOUT": 1}
        assert s["gross_expectancy_r"] == pytest.approx((3.0 - 2.0 + 0.5) / 5)
        assert s["report"]["expectancy_r"] == pytest.approx(s["gross_expectancy_r"])

    def test_cost_lowers_net_expectancy_by_the_average_cost_r(self) -> None:
        ts = many_trades([1.5, -1.0, 1.5, -1.0])
        gross = bt.summarize(ts, 0.0, seed=1)["report"]["expectancy_r"]
        net = bt.summarize(ts, 10.0, seed=1)["report"]["expectancy_r"]
        assert gross - net == pytest.approx(0.1)

    def test_empty_input_is_handled(self) -> None:
        s = bt.summarize([], 10.0, seed=1)
        assert s["n"] == 0 and s["report"]["level"] == "yetarli emas"

    def test_per_symbol_breakdown(self) -> None:
        a = trade("TP", symbol="AAA")
        b = trade("SL", symbol="BBB", exit_price=99.0)
        s = bt.summarize([a, b], 0.0, seed=1)
        assert set(s["by_symbol"]) == {"AAA", "BBB"}
        assert s["by_symbol"]["AAA"]["n"] == 1


class TestVerdict:
    def reports(self, rs: List[float], cost: float = 0.0) -> Tuple[Any, Any, Any]:
        ts = many_trades(rs)
        first, second = bt.split_chronological(ts, 0.5)
        return (
            bt.summarize(ts, cost, seed=1)["report"],
            bt.summarize(first, cost, seed=1)["report"],
            bt.summarize(second, cost, seed=1)["report"],
        )

    def test_small_samples_are_never_called_an_edge(self) -> None:
        allr, a, b = self.reports([1.5, 1.5, 1.5, 1.5])
        assert bt.verdict(allr, a, b) == bt.VERDICT_INSUFFICIENT

    def test_clearly_positive_and_stable_sample(self) -> None:
        allr, a, b = self.reports(([1.5] * 3 + [-1.0] * 1) * 15)
        assert bt.verdict(allr, a, b) == bt.VERDICT_EDGE

    def test_positive_halves_but_interval_crossing_zero_is_not_an_edge(self) -> None:
        pattern = [1.5] * 9 + [-1.0] * 11
        allr, a, b = self.reports(pattern * 2)
        assert allr["expectancy_r"] > 0 and a["expectancy_r"] > 0
        assert b["expectancy_r"] > 0
        assert allr["bootstrap"]["ci_low"] <= 0
        assert bt.verdict(allr, a, b) == bt.VERDICT_NO_EDGE

    def test_negative_expectancy_is_reported_as_not_proven(self) -> None:
        allr, a, b = self.reports(([1.5] * 1 + [-1.0] * 3) * 15)
        assert bt.verdict(allr, a, b) == bt.VERDICT_NO_EDGE

    def test_positive_but_unstable_halves_is_not_an_edge(self) -> None:
        good = [1.5] * 25 + [-1.0] * 5
        bad = [1.5] * 8 + [-1.0] * 22
        allr, a, b = self.reports(good + bad)
        assert bt.verdict(allr, a, b) in (bt.VERDICT_UNSTABLE, bt.VERDICT_NO_EDGE)
        assert bt.verdict(allr, a, b) != bt.VERDICT_EDGE


class TestReportText:
    def test_report_has_honest_sections(self) -> None:
        res = bt.CollectResult(trades=many_trades(([1.5] * 3 + [-1.0]) * 12))
        text = bt.build_report({"X": res}, cost_bps=10.0, seed=1)
        for needle in (
            "BACKTEST",
            "Birinchi yarim",
            "Ikkinchi yarim",
            "Xarajat",
            "kafolat",
        ):
            assert needle in text

    def test_report_does_not_claim_zero_cost_when_cost_is_applied(self) -> None:
        res = bt.CollectResult(trades=many_trades(([1.5] * 3 + [-1.0]) * 12))
        text = bt.build_report({"X": res}, cost_bps=10.0, seed=1)
        assert "xarajat 0.0R hisobga olingan" not in text
        assert "xarajat bilan sof" in text

    def test_report_explains_how_wins_are_counted(self) -> None:
        res = bt.CollectResult(trades=many_trades(([1.5] * 3 + [-1.0]) * 12))
        text = bt.build_report({"X": res}, cost_bps=10.0, seed=1)
        assert "sof R ishorasi" in text

    def test_report_mentions_every_symbol(self) -> None:
        a = bt.CollectResult(trades=many_trades([1.5, -1.0]))
        b = bt.CollectResult(trades=[])
        text = bt.build_report({"AAA": a, "BBB": b}, cost_bps=0.0, seed=1)
        assert "AAA" in text and "BBB" in text


# -------------------------------------------------------------- normalize_ohlcv
class TestNormalize:
    def test_epoch_ms_column_becomes_a_utc_index(self) -> None:
        raw = pd.DataFrame(
            {
                "timestamp": [1767571200000, 1767572100000],
                "open": [1.0, 1.1],
                "high": [1.2, 1.3],
                "low": [0.9, 1.0],
                "close": [1.1, 1.2],
                "volume": [5.0, 6.0],
            }
        )
        df = bt.normalize_ohlcv(raw)
        assert str(df.index.tz) == "UTC"
        assert df.index.is_monotonic_increasing and len(df) == 2

    def test_sorts_dedupes_and_drops_nan(self) -> None:
        idx = pd.to_datetime(
            [
                "2026-01-05 00:15",
                "2026-01-05 00:00",
                "2026-01-05 00:15",
                "2026-01-05 00:30",
            ],
            utc=True,
        )
        raw = pd.DataFrame(
            {
                "open": [1, 1, 1, np.nan],
                "high": [2, 2, 2, 2],
                "low": [0, 0, 0, 0],
                "close": [1, 1, 1, 1],
                "volume": [1, 1, 1, 1],
            },
            index=idx,
        )
        df = bt.normalize_ohlcv(raw)
        assert len(df) == 2 and df.index.is_unique and df.index.is_monotonic_increasing

    def test_naive_index_is_taken_as_utc(self) -> None:
        raw = pd.DataFrame(
            {
                "open": [1.0],
                "high": [2.0],
                "low": [0.5],
                "close": [1.5],
                "volume": [1.0],
            },
            index=pd.to_datetime(["2026-01-05 00:00"]),
        )
        assert str(bt.normalize_ohlcv(raw).index.tz) == "UTC"

    def test_missing_columns_raise(self) -> None:
        with pytest.raises(ValueError):
            bt.normalize_ohlcv(
                pd.DataFrame({"close": [1.0]}, index=pd.to_datetime(["2026-01-05"]))
            )


# ---------------------------------------------------- end-to-end real indicator
def random_walk(n: int, seed: int) -> Any:
    rnd = np.random.default_rng(seed)
    close = 100 + np.cumsum(rnd.normal(0, 0.25, n))
    open_ = np.concatenate([[100.0], close[:-1]])
    high = np.maximum(open_, close) + rnd.uniform(0.0, 0.3, n)
    low = np.minimum(open_, close) - rnd.uniform(0.0, 0.3, n)
    idx = pd.date_range("2026-01-05", periods=n, freq="15min", tz="UTC")
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": 1.0},
        index=idx,
    )


def test_end_to_end_with_the_real_indicator_keeps_all_invariants() -> None:
    from core.indicator import GeminiIndicator

    ind = GeminiIndicator({"smc": {"min_quality": 50.0}})
    df = random_walk(900, seed=4)

    def generate(window: Any, symbol: str, htf: Any) -> Any:
        return ind.generate_signal(window, symbol, "15m", 0, htf_df=htf)

    res = bt.collect_trades(
        df,
        "SYN",
        generate,
        htf_df=bt.resample_ohlc(df, "1h"),
        min_quality=50.0,
        max_hold=40,
    )
    assert res.scanned > 0
    for t in res.trades:
        assert math.isfinite(t.r_gross) and t.bars_held >= 1
        assert t.kind in ("TP", "SL", "TIMEOUT")
        if t.direction == "buy":
            assert t.sl < t.entry < t.tp1
        else:
            assert t.sl > t.entry > t.tp1
        if t.kind == "SL":
            assert t.r_gross == pytest.approx(-1.0)
    times = [t.signal_time for t in res.trades]
    assert times == sorted(times)
    # bir vaqtda bitta savdo: keyingi signal oldingi savdo yopilgandan keyin
    for a, b in zip(res.trades, res.trades[1:]):
        assert b.signal_time >= a.signal_time + a.bars_held * BAR


def test_resample_ohlc_aggregates_correctly() -> None:
    df = make_df(
        [(1, 2, 0.5, 1.5), (1.5, 3, 1, 2), (2, 2.5, 0.8, 1.0), (1.0, 1.2, 0.7, 0.9)]
    )
    out = bt.resample_ohlc(df, "1h")
    assert len(out) == 1
    row = out.iloc[0]
    assert (row["open"], row["high"], row["low"], row["close"]) == (1, 3, 0.5, 0.9)


def test_summarize_uses_profit_probability_assess() -> None:
    ts = many_trades([1.5, -1.0] * 20)
    s = bt.summarize(ts, 0.0, seed=2)
    direct = pp.assess([t.r_net(0.0) for t in ts], n_future=100, risk_pct=1.0, seed=2)
    assert s["report"]["expectancy_r"] == pytest.approx(direct["expectancy_r"])
