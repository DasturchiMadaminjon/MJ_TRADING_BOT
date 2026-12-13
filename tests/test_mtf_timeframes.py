"""Haqiqiy yuqori vaqt oynasi (MTF): 1h skanerda "yuqori" oyna 1h bo'lmasin."""

import asyncio
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from core.watcher import MarketWatcher
from utils.timeframes import AUTO_HTF, resolve_htf


class TestResolveHtf:
    @pytest.mark.parametrize(
        "base,expected",
        [
            ("1m", "15m"),
            ("5m", "1h"),
            ("15m", "1h"),
            ("30m", "4h"),
            ("1h", "4h"),
            ("4h", "1d"),
        ],
    )
    def test_auto_picks_strictly_higher_timeframe(self, base, expected):
        assert resolve_htf(base, {}) == expected
        assert resolve_htf(base, None) == expected

    def test_explicit_setting_wins(self):
        assert resolve_htf("15m", {"higher_tf": "1d"}) == "1d"

    def test_invalid_explicit_value_falls_back_to_auto(self):
        assert resolve_htf("1h", {"higher_tf": "banan"}) == "4h"

    def test_unknown_base_returns_base(self):
        assert resolve_htf("7m", {}) == "7m"

    def test_daily_has_no_higher_supported_timeframe(self):
        assert resolve_htf("1d", {}) == "1d"

    def test_auto_map_is_always_strictly_higher_or_equal_for_top(self):
        order = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"]
        for base, htf in AUTO_HTF.items():
            assert order.index(htf) > order.index(base)


def _ohlcv(n=260, up=True):
    step = 0.1 if up else -0.1
    close = 100 + np.arange(n) * step
    return pd.DataFrame({"close": close, "open": close, "high": close, "low": close})


class FakeExchange:
    def __init__(self):
        self.calls = []

    async def fetch_ohlcv(self, symbol, tf, limit=300, **kw):
        self.calls.append(tf)
        return _ohlcv()


def _watcher(cfg):
    ex = FakeExchange()
    return MarketWatcher(cfg, ex), ex


class TestWatcherUsesHigherTimeframe:
    def test_1h_scan_requests_4h_not_1h(self):
        w, ex = _watcher({"timeframe": "1h"})
        trend = asyncio.run(w.get_htf_trend("XAU/USD"))
        assert ex.calls == ["4h"]
        assert trend == "bullish"

    def test_15m_scan_requests_1h(self):
        w, ex = _watcher({"timeframe": "15m"})
        asyncio.run(w.get_htf_trend("XAU/USD"))
        assert ex.calls == ["1h"]

    def test_explicit_higher_tf_is_respected(self):
        w, ex = _watcher({"timeframe": "1h", "mtf": {"higher_tf": "1d"}})
        asyncio.run(w.get_htf_trend("XAU/USD"))
        assert ex.calls == ["1d"]

    def test_config_reload_changes_timeframe_used(self):
        w, ex = _watcher({"timeframe": "1h"})
        w.cfg = {"timeframe": "15m"}  # bot.py har siklda cfg ni almashtiradi
        asyncio.run(w.get_htf_trend("XAU/USD"))
        assert ex.calls == ["1h"]

    def test_disabled_mtf_returns_none_without_fetching(self):
        w, ex = _watcher({"timeframe": "1h", "mtf": {"enabled": False}})
        assert asyncio.run(w.get_htf_trend("XAU/USD")) is None
        assert ex.calls == []

    def test_htf_timeframe_helper_matches_resolver(self):
        w, _ = _watcher({"timeframe": "30m"})
        assert w.htf_timeframe() == "4h"
        w.cfg = MagicMock()
        w.cfg.get.side_effect = lambda k, d=None: {"timeframe": "5m"}.get(k, d)
        assert w.htf_timeframe() == "1h"
