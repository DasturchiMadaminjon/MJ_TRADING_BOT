"""Virtual monitor: natija sham high/low bo'yicha (oxirgi narx emas)."""

import asyncio
import threading
from unittest.mock import AsyncMock, MagicMock

import pandas as pd
import pytest

from bot import GeminiBot
from utils.outcome import bars_since, evaluate_outcome


def bars(rows, start="2026-01-05 10:00", freq="15min"):
    """rows: [(high, low, close), ...]"""
    idx = pd.date_range(start, periods=len(rows), freq=freq, tz="UTC")
    return pd.DataFrame(rows, columns=["high", "low", "close"], index=idx)


class TestEvaluateOutcome:
    def test_buy_tp_touched_by_wick_even_if_close_is_lower(self):
        df = bars([(111.0, 100.0, 104.0)])
        assert evaluate_outcome("BUY", sl=90.0, tp1=110.0, df=df) == "WIN (TP1)"

    def test_buy_sl_touched_by_wick_even_if_close_recovers(self):
        df = bars([(105.0, 89.0, 102.0)])
        assert evaluate_outcome("BUY", sl=90.0, tp1=110.0, df=df) == "LOSS (SL)"

    def test_same_bar_touches_both_is_conservative_loss(self):
        df = bars([(111.0, 89.0, 100.0)])
        assert evaluate_outcome("BUY", sl=90.0, tp1=110.0, df=df) == "LOSS (SL)"

    def test_first_touch_wins_across_bars(self):
        win_first = bars([(111.0, 99.0, 105.0), (100.0, 85.0, 90.0)])
        assert evaluate_outcome("BUY", 90.0, 110.0, win_first) == "WIN (TP1)"
        loss_first = bars([(105.0, 89.0, 95.0), (115.0, 99.0, 112.0)])
        assert evaluate_outcome("BUY", 90.0, 110.0, loss_first) == "LOSS (SL)"

    def test_sell_side(self):
        win = bars([(101.0, 89.5, 95.0)])
        assert evaluate_outcome("SELL", sl=110.0, tp1=90.0, df=win) == "WIN (TP1)"
        loss = bars([(111.0, 99.0, 100.0)])
        assert evaluate_outcome("sell", sl=110.0, tp1=90.0, df=loss) == "LOSS (SL)"

    def test_nothing_touched_or_no_bars_is_none(self):
        assert (
            evaluate_outcome("BUY", 90.0, 110.0, bars([(105.0, 95.0, 100.0)])) is None
        )
        assert evaluate_outcome("BUY", 90.0, 110.0, bars([])) is None
        assert evaluate_outcome("BUY", 90.0, 110.0, None) is None

    def test_falls_back_to_close_when_high_low_missing(self):
        df = pd.DataFrame(
            {"close": [115.0]}, index=[pd.Timestamp("2026-01-05 10:00", tz="UTC")]
        )
        assert evaluate_outcome("BUY", 90.0, 110.0, df) == "WIN (TP1)"


class TestBarsSince:
    def test_only_bars_opened_at_or_after_signal_time(self):
        df = bars([(1, 1, 1)] * 6, start="2026-01-05 10:00")  # 10:00 ... 11:15
        out = bars_since(df, "2026-01-05 10:30:00")
        assert list(out.index.strftime("%H:%M")) == ["10:30", "10:45", "11:00", "11:15"]

    def test_signal_time_between_bars_skips_the_partial_bar(self):
        df = bars([(1, 1, 1)] * 4, start="2026-01-05 10:00")
        out = bars_since(df, "2026-01-05 10:07:00")
        assert list(out.index.strftime("%H:%M")) == ["10:15", "10:30", "10:45"]

    def test_naive_index_is_treated_as_utc(self):
        df = bars([(1, 1, 1)] * 3, start="2026-01-05 10:00").tz_localize(None)
        assert len(bars_since(df, pd.Timestamp("2026-01-05 10:15"))) == 2

    def test_non_utc_index_is_converted(self):
        df = bars([(1, 1, 1)] * 3, start="2026-01-05 10:00").tz_convert("Asia/Tashkent")
        assert len(bars_since(df, "2026-01-05 10:15:00")) == 2

    def test_missing_timestamp_returns_all_bars(self):
        df = bars([(1, 1, 1)] * 3)
        assert len(bars_since(df, None)) == 3


def make_monitor_bot(price_df):
    bot = GeminiBot.__new__(GeminiBot)
    bot.db = MagicMock()
    bot.exchange = MagicMock()
    bot.exchange.fetch_ohlcv = AsyncMock(return_value=price_df)
    bot.telegram = MagicMock()
    bot.telegram.send = AsyncMock()
    bot.telegram.price_alerts = {}
    bot.telegram.onboarding_done = set()
    bot.cfg = {"tp": {"tp1_mult": 1.5}, "trend": {"risk_perc": 2.0}}
    bot.bot_state = {"terminal": {"balance": 1000.0}, "loss_streak": 0}
    bot.lock = threading.Lock()
    bot.trades = MagicMock()
    bot.trades.loss_streak = 0
    bot.trades._sent_signals = {}
    return bot


async def run_once(bot, monkeypatch):
    async def stop(_):
        raise asyncio.CancelledError

    monkeypatch.setattr("asyncio.sleep", stop)
    monkeypatch.setattr("bot.save_state", MagicMock())
    monkeypatch.setattr("bot.save_extras", MagicMock())
    with pytest.raises(asyncio.CancelledError):
        await bot._monitor_loop()


@pytest.mark.asyncio
async def test_intrabar_tp_touch_is_not_missed(monkeypatch):
    # signal 10:00 da; 10:15 shamida high TP1 (110) ga tegdi, oxirgi close esa pastda
    df = bars([(101.0, 99.0, 100.0), (111.0, 100.0, 104.0), (103.0, 98.0, 100.5)])
    bot = make_monitor_bot(df)
    bot.db.get_pending_signals.return_value = [
        (7, "XAU/USD", "BUY", 100.0, 90.0, 110.0, "2026-01-05 10:00:00")
    ]
    await run_once(bot, monkeypatch)
    bot.db.update_signal_result.assert_called_once_with(7, "WIN (TP1)")


@pytest.mark.asyncio
async def test_bars_before_signal_do_not_contaminate_result(monkeypatch):
    # 09:45 shamida low SL (90) dan pastga tushgan, lekin signal 10:00 da berilgan
    df = bars(
        [(101.0, 85.0, 95.0), (102.0, 99.0, 100.0), (103.0, 99.5, 101.0)],
        start="2026-01-05 09:45",
    )
    bot = make_monitor_bot(df)
    bot.db.get_pending_signals.return_value = [
        (8, "XAU/USD", "BUY", 100.0, 90.0, 110.0, "2026-01-05 10:00:00")
    ]
    await run_once(bot, monkeypatch)
    bot.db.update_signal_result.assert_not_called()


@pytest.mark.asyncio
async def test_fetch_window_covers_signal_age(monkeypatch):
    df = bars([(101.0, 99.0, 100.0)] * 5)
    bot = make_monitor_bot(df)
    bot.db.get_pending_signals.return_value = [
        (9, "XAU/USD", "BUY", 100.0, 90.0, 110.0, "2026-01-05 10:00:00")
    ]
    await run_once(bot, monkeypatch)
    _, tf = bot.exchange.fetch_ohlcv.call_args[0][:2]
    limit = bot.exchange.fetch_ohlcv.call_args.kwargs.get("limit")
    assert tf == "15m"
    assert limit is not None and limit >= 4


class TestBarsNeeded:
    def test_no_timestamp_gives_minimal_window(self):
        from utils.outcome import bars_needed

        assert bars_needed(None) == 2

    def test_scales_with_age_and_is_clamped(self):
        from utils.outcome import bars_needed

        now = "2026-01-05 12:00:00"
        assert bars_needed("2026-01-05 11:59:00", now=now) == 4  # eng kami
        assert (
            bars_needed("2026-01-05 10:00:00", now=now) == 11
        )  # 120 daqiqa = 8 sham + 3
        assert bars_needed("2025-01-01 00:00:00", now=now) == 500  # yuqori chegara
