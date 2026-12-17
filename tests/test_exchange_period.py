"""utils/exchange: soatlik (1h/4h) so'rov hajmini kerakli shamlar soniga moslash.

Muammo (foydalanuvchi diagnostikasi, yfinance 1.2.0): 1h uchun period=730d ~478 KB, 17 ming
qator; sekin tarmoqda 10 soniyalik standart timeout'dan oshib, yfinance buni
"possibly delisted; no price data found" deb ko'rsatadi (730d: 1/3-2/3 muvaffaqiyat;
365d, 90d va 30d: 3/3). Bot esa bir necha yuz sham ishlatadi.
"""

import asyncio
import logging
from unittest.mock import patch

import pandas as pd
import pytest

from utils import exchange as ex
from utils.exchange import ExchangeClient


def hourly_df(rows: int) -> pd.DataFrame:
    """Uzluksiz soatlik sham jadvali (kichik harfli ustunlar, UTC indeks)."""
    idx = pd.date_range(end=pd.Timestamp("2026-12-17 12:00", tz="UTC"), periods=rows, freq="h")
    return pd.DataFrame(
        {"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10.0}, index=idx
    )


def client() -> ExchangeClient:
    return ExchangeClient({"exchange": {"cache_ttl_sec": 0}})


def run_download(c, symbol, timeframe, limit, fake):
    with patch("utils.exchange._fetch_sync", side_effect=fake):
        return asyncio.run(c._download(symbol, timeframe, limit))


# ── period_for ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "timeframe, bars, expected",
    [
        ("1h", 150, "30d"),      # watcher: 100 + 50
        ("4h", 930, "90d"),      # HTF: (200 + 20) * 4 + 50
        ("1h", 3000, "365d"),
        ("1h", 100_000, "730d"),  # chegara: Yahoo 1h uchun 730 kundan oshirmaydi
        ("4h", 100_000, "730d"),
    ],
)
def test_period_for_hourly_is_sized_to_bars(timeframe, bars, expected):
    assert ex.period_for(timeframe, bars) == expected


@pytest.mark.parametrize(
    "timeframe, expected",
    [("15m", "60d"), ("5m", "60d"), ("1m", "7d"), ("1d", "max"), ("zzz", "8d")],
)
def test_period_for_other_timeframes_keep_configured_period(timeframe, expected):
    assert ex.period_for(timeframe, 150) == expected


def test_period_for_never_exceeds_ceiling_and_is_monotonic():
    ceiling = int(ex.PERIOD_DAYS["1h"].rstrip("d"))
    previous = 0
    for bars in range(1, 40_000, 97):
        days = int(ex.period_for("1h", bars).rstrip("d"))
        assert days <= ceiling
        assert days >= previous
        previous = days


def test_period_for_covers_needed_bars_for_slowest_supported_market():
    """Haftasiga >= 100 soatlik sham bo'lgan bozor (forex, oltin, kripto) uchun yetarli."""
    for bars in (150, 500, 930, 2000, 5000):
        days = int(ex.period_for("1h", bars).rstrip("d"))
        assert days / 7 * ex.HOURLY_BARS_PER_WEEK_MIN >= bars


# ── next_period ──────────────────────────────────────────────────────────────

def test_next_period_climbs_one_step_and_stops_at_ceiling():
    assert ex.next_period("1h", "30d") == "90d"
    assert ex.next_period("1h", "365d") == "730d"
    assert ex.next_period("1h", "730d") is None
    assert ex.next_period("4h", "90d") == "180d"


def test_next_period_is_none_for_unsized_timeframes():
    assert ex.next_period("15m", "60d") is None
    assert ex.next_period("1d", "max") is None


# ── _fetch_sync: timeout ─────────────────────────────────────────────────────

def test_fetch_sync_passes_a_longer_timeout_to_yfinance():
    seen = {}

    class FakeTicker:
        def __init__(self, ticker):
            pass

        def history(self, **kw):
            seen.update(kw)
            return hourly_df(10).rename(columns=str.title)

    with patch.object(ex.yf, "Ticker", FakeTicker):
        assert ex._fetch_sync("GBPUSD=X", "1h", "90d", 10) is not None

    assert ex.YAHOO_TIMEOUT_SEC > 10, "standart 10 s sekin tarmoqda yetmaydi"
    assert seen["timeout"] == ex.YAHOO_TIMEOUT_SEC
    assert seen["period"] == "90d" and seen["interval"] == "1h"


def test_final_warning_mentions_timeout_as_a_possible_cause(caplog):
    class EmptyTicker:
        def __init__(self, ticker):
            pass

        def history(self, **kw):
            return pd.DataFrame()

    with patch.object(ex.yf, "Ticker", EmptyTicker), patch("time.sleep"), caplog.at_level(
        logging.WARNING, logger="utils.exchange"
    ):
        assert ex._fetch_sync("USDCHF=X", "1h", "90d", 10) is None

    text = " ".join(r.getMessage() for r in caplog.records)
    assert "bo'sh javob" in text and "timeout" in text.lower()


# ── _download: davr tanlash va ko'tarish ─────────────────────────────────────

def test_download_requests_sized_period_for_hourly_timeframes():
    periods = []

    def fake(ticker, interval, period, limit):
        periods.append((interval, period))
        return hourly_df(1500)

    c = client()
    assert run_download(c, "GBP/USD", "1h", 100, fake) is not None
    assert run_download(c, "GBP/USD", "4h", 220, fake) is not None
    assert periods == [("1h", "30d"), ("1h", "90d")]


def test_download_keeps_configured_period_for_15m():
    periods = []

    def fake(ticker, interval, period, limit):
        periods.append(period)
        return hourly_df(500)

    assert run_download(client(), "XAU/USD", "15m", 100, fake) is not None
    assert periods == ["60d"]


def test_download_escalates_period_when_too_few_bars_returned():
    periods = []

    def fake(ticker, interval, period, limit):
        periods.append(period)
        return hourly_df(40 if period == "30d" else 300)

    df = run_download(client(), "AAPL", "1h", 100, fake)
    assert periods == ["30d", "90d"]
    assert df is not None and len(df) == 100


def test_download_escalation_stops_at_ceiling():
    periods = []

    def fake(ticker, interval, period, limit):
        periods.append(period)
        return hourly_df(40)

    assert run_download(client(), "AAPL", "1h", 100, fake) is None
    assert periods == ["30d", "90d", "180d", "365d", "730d"]


def test_download_does_not_escalate_on_network_failure():
    periods = []

    def fake(ticker, interval, period, limit):
        periods.append(period)
        return None

    assert run_download(client(), "GBP/USD", "1h", 100, fake) is None
    assert periods == ["30d"], "tarmoq xatosida katta so'rov yordam bermaydi"
