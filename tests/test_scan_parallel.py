"""bot.py skaneri: simvollar parallel (cheklangan), bitta xato boshqalarni to'xtatmaydi,
haqiqiy yuqori oyna (MTF) yuklanadi."""

import asyncio
import threading
import time
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pandas as pd
import pytest

import bot as bot_module
from bot import GeminiBot
from core.watcher import MarketWatcher


def _bare_bot(cfg):
    bot = object.__new__(GeminiBot)
    bot.cfg = cfg
    return bot


class Tracker:
    def __init__(self, delay=0.05, fail_for=()):
        self.delay, self.fail_for = delay, set(fail_for)
        self.running = self.peak = 0
        self.done = []

    async def scan(self, s):
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            await asyncio.sleep(self.delay)
            if s in self.fail_for:
                raise RuntimeError("birja xatosi")
            self.done.append(s)
        finally:
            self.running -= 1


SYMBOLS = ["A", "B", "C", "D", "E", "F"]


class TestScanAll:
    def test_runs_up_to_concurrency_limit_in_parallel(self):
        bot = _bare_bot(
            {"symbols": SYMBOLS, "scan": {"concurrency": 3, "pause_sec": 0}}
        )
        tr = Tracker()
        bot._scan_symbol = tr.scan
        t0 = time.perf_counter()
        asyncio.run(bot._scan_all())
        elapsed = time.perf_counter() - t0
        assert tr.peak == 3
        assert sorted(tr.done) == SYMBOLS
        assert (
            elapsed < 6 * 0.05 * 0.75
        ), "parallel bo'lsa ketma-ket vaqtdan ancha qisqa bo'lishi kerak"

    def test_concurrency_one_is_sequential(self):
        bot = _bare_bot(
            {"symbols": SYMBOLS, "scan": {"concurrency": 1, "pause_sec": 0}}
        )
        tr = Tracker(delay=0.01)
        bot._scan_symbol = tr.scan
        asyncio.run(bot._scan_all())
        assert tr.peak == 1
        assert tr.done == SYMBOLS

    def test_default_concurrency_is_bounded(self):
        bot = _bare_bot({"symbols": SYMBOLS * 3, "scan": {"pause_sec": 0}})
        tr = Tracker(delay=0.02)
        bot._scan_symbol = tr.scan
        asyncio.run(bot._scan_all())
        assert 1 < tr.peak <= 3

    @pytest.mark.parametrize("bad", ["0", "-2", "x", None])
    def test_invalid_concurrency_falls_back_to_safe_value(self, bad):
        bot = _bare_bot(
            {"symbols": SYMBOLS, "scan": {"concurrency": bad, "pause_sec": 0}}
        )
        tr = Tracker(delay=0.01)
        bot._scan_symbol = tr.scan
        asyncio.run(bot._scan_all())
        assert 1 <= tr.peak <= 3
        assert sorted(tr.done) == SYMBOLS

    def test_one_failing_symbol_does_not_stop_the_others(self):
        bot = _bare_bot(
            {"symbols": SYMBOLS, "scan": {"concurrency": 2, "pause_sec": 0}}
        )
        tr = Tracker(delay=0.01, fail_for=["B"])
        bot._scan_symbol = tr.scan
        asyncio.run(bot._scan_all())
        assert sorted(tr.done) == ["A", "C", "D", "E", "F"]

    def test_pause_is_kept_between_symbols_in_one_slot(self):
        bot = _bare_bot(
            {"symbols": ["A", "B"], "scan": {"concurrency": 1, "pause_sec": 0.1}}
        )
        tr = Tracker(delay=0)
        bot._scan_symbol = tr.scan
        t0 = time.perf_counter()
        asyncio.run(bot._scan_all())
        assert time.perf_counter() - t0 >= 0.18


def _ohlcv(tf_tag, n=260):
    close = 100 + np.arange(n) * 0.1
    df = pd.DataFrame(
        {
            "open": close,
            "high": close + 0.2,
            "low": close - 0.2,
            "close": close,
            "volume": 1.0,
        },
        index=pd.date_range("2026-01-01", periods=n, freq="1h"),
    )
    df.attrs["tf"] = tf_tag
    return df


class FakeExchange:
    def __init__(self):
        self.calls = []

    async def fetch_ohlcv(self, symbol, tf, limit=300, **kw):
        self.calls.append((symbol, tf, limit))
        return _ohlcv(tf)


def _scan_bot(cfg_extra=None):
    cfg = {"symbols": ["XAU/USD"], "timeframe": "1h", "smc": {"min_quality": 75.0}}
    cfg.update(cfg_extra or {})
    bot = _bare_bot(cfg)
    bot.exchange = FakeExchange()
    bot.watcher = MarketWatcher(cfg, bot.exchange)
    bot.lock = threading.Lock()
    bot.bot_state = {"symbols": {"XAU/USD": {"price": 0.0}}, "loss_streak": 0}
    bot.trades = MagicMock()
    bot.trades.loss_streak = 0
    bot.trades._sent_signals = {}
    bot.trades.process_and_send_signal = AsyncMock()
    bot.telegram = MagicMock()
    bot.telegram.price_alerts = {}
    bot.telegram.onboarding_done = set()
    bot._process_pending_signals = AsyncMock()
    bot._review_signal = AsyncMock(return_value=("ok", "AI: tasdiqlandi"))
    return bot


class _Sig:
    quality = 90.0
    direction = "buy"


@pytest.fixture
def io_stubs():
    with patch.object(bot_module, "save_state"), patch.object(
        bot_module, "save_extras"
    ), patch.object(
        bot_module, "generate_chart_buffer", new=AsyncMock(return_value=b"png")
    ):
        yield


class TestScanSymbol:
    def test_htf_df_comes_from_a_real_higher_timeframe(self, io_stubs):
        bot = _scan_bot()
        captured = {}

        def fake_generate(self_, df, symbol, tf, loss_streak, htf_df=None):
            captured["htf_df"] = htf_df
            return None

        with patch("core.indicator.GeminiIndicator.generate_signal", new=fake_generate):
            asyncio.run(bot._scan_symbol("XAU/USD"))
        assert captured["htf_df"] is not None
        assert captured["htf_df"].attrs["tf"] == "4h"
        tfs = {tf for _, tf, _ in bot.exchange.calls}
        assert tfs == {"1h", "4h"}

    def test_mtf_disabled_does_not_fetch_or_pass_htf(self, io_stubs):
        bot = _scan_bot({"mtf": {"enabled": False}})
        captured = {}

        def fake_generate(self_, df, symbol, tf, loss_streak, htf_df=None):
            captured["htf_df"] = htf_df
            return None

        with patch("core.indicator.GeminiIndicator.generate_signal", new=fake_generate):
            asyncio.run(bot._scan_symbol("XAU/USD"))
        assert captured["htf_df"] is None
        assert {tf for _, tf, _ in bot.exchange.calls} == {"1h"}

    def test_signal_is_sent_when_review_is_ok(self, io_stubs):
        bot = _scan_bot()
        with patch(
            "core.indicator.GeminiIndicator.generate_signal", return_value=_Sig()
        ):
            asyncio.run(bot._scan_symbol("XAU/USD"))
        bot.trades.process_and_send_signal.assert_awaited_once()

    def test_signal_is_not_sent_when_review_blocks(self, io_stubs):
        bot = _scan_bot()
        bot._review_signal = AsyncMock(return_value=("news", ""))
        with patch(
            "core.indicator.GeminiIndicator.generate_signal", return_value=_Sig()
        ):
            asyncio.run(bot._scan_symbol("XAU/USD"))
        bot.trades.process_and_send_signal.assert_not_awaited()

    def test_empty_data_is_skipped_quietly(self, io_stubs):
        bot = _scan_bot()
        bot.exchange.fetch_ohlcv = AsyncMock(return_value=None)
        asyncio.run(bot._scan_symbol("XAU/USD"))
        bot._process_pending_signals.assert_not_awaited()
