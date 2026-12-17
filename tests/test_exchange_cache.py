"""utils/exchange.py: qisqa muddatli kesh (bir xil so'rov takrorlanmasin) va
yopilmagan shamni olib tashlash imkoniyati."""

import asyncio
import time
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from utils.exchange import ExchangeClient, drop_unclosed


def make_df(n=120, end="2026-12-10 12:00"):
    idx = pd.date_range(end=pd.Timestamp(end, tz="UTC"), periods=n, freq="1h")
    return pd.DataFrame(
        {"open": 1.0, "high": 2.0, "low": 0.5, "close": 1.5, "volume": 10.0}, index=idx
    )


@pytest.fixture
def client():
    return ExchangeClient({"exchange": {"name": "yahoo"}})


# ── kesh ──────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_same_request_is_served_from_cache(client):
    with patch("utils.exchange._fetch_sync", return_value=make_df()) as fetch:
        a = await client.fetch_ohlcv("EUR/USD", "1h", limit=60)
        b = await client.fetch_ohlcv("EUR/USD", "1h", limit=60)
    assert fetch.call_count == 1
    assert len(a) == len(b) == 60


@pytest.mark.asyncio
async def test_different_limit_or_timeframe_is_a_different_entry(client):
    with patch("utils.exchange._fetch_sync", return_value=make_df()) as fetch:
        await client.fetch_ohlcv("EUR/USD", "1h", limit=60)
        await client.fetch_ohlcv("EUR/USD", "1h", limit=80)
        await client.fetch_ohlcv("EUR/USD", "15m", limit=60)
        await client.fetch_ohlcv("GBP/USD", "1h", limit=60)
    assert fetch.call_count == 4


@pytest.mark.asyncio
async def test_cache_expires_after_the_ttl(client):
    now = [1000.0]
    client._clock = lambda: now[0]
    with patch("utils.exchange._fetch_sync", return_value=make_df()) as fetch:
        await client.fetch_ohlcv("EUR/USD", "1h", limit=60)
        now[0] += client.cache_ttl_sec - 1
        await client.fetch_ohlcv("EUR/USD", "1h", limit=60)
        assert fetch.call_count == 1
        now[0] += 2
        await client.fetch_ohlcv("EUR/USD", "1h", limit=60)
        assert fetch.call_count == 2


@pytest.mark.asyncio
async def test_ttl_zero_disables_the_cache():
    c = ExchangeClient({"exchange": {"cache_ttl_sec": 0}})
    with patch("utils.exchange._fetch_sync", return_value=make_df()) as fetch:
        await c.fetch_ohlcv("EUR/USD", "1h", limit=60)
        await c.fetch_ohlcv("EUR/USD", "1h", limit=60)
    assert fetch.call_count == 2


@pytest.mark.asyncio
async def test_failures_are_not_cached(client):
    with patch("utils.exchange._fetch_sync", side_effect=[None, make_df()]) as fetch:
        assert await client.fetch_ohlcv("EUR/USD", "1h", limit=60) is None
        assert await client.fetch_ohlcv("EUR/USD", "1h", limit=60) is not None
    assert fetch.call_count == 2


@pytest.mark.asyncio
async def test_caller_cannot_poison_the_cache(client):
    with patch("utils.exchange._fetch_sync", return_value=make_df()):
        first = await client.fetch_ohlcv("EUR/USD", "1h", limit=60)
        first.loc[:, "close"] = 999.0
        second = await client.fetch_ohlcv("EUR/USD", "1h", limit=60)
    assert (second["close"] == 1.5).all()


@pytest.mark.asyncio
async def test_parallel_identical_requests_hit_the_network_once(client):
    calls = MagicMock()

    def slow(*args):
        calls()
        time.sleep(0.05)
        return make_df()

    with patch("utils.exchange._fetch_sync", side_effect=slow):
        results = await asyncio.gather(
            *[client.fetch_ohlcv("EUR/USD", "1h", limit=60) for _ in range(5)]
        )
    assert calls.call_count == 1
    assert all(len(r) == 60 for r in results)


# ── yopilmagan sham ───────────────────────────────────────────────────────────
def test_drop_unclosed_removes_the_forming_candle():
    df = make_df(end="2026-12-10 12:00")  # 12:00 sham 13:00 da yopiladi
    now = pd.Timestamp("2026-12-10 12:20", tz="UTC")
    out = drop_unclosed(df, "1h", now)
    assert len(out) == len(df) - 1
    assert out.index[-1] == pd.Timestamp("2026-12-10 11:00", tz="UTC")


def test_drop_unclosed_keeps_a_closed_last_candle():
    df = make_df(end="2026-12-10 12:00")
    now = pd.Timestamp("2026-12-10 13:00:01", tz="UTC")
    assert len(drop_unclosed(df, "1h", now)) == len(df)


@pytest.mark.parametrize(
    "tf, bar_min", [("5m", 5), ("15m", 15), ("4h", 240), ("1d", 1440)]
)
def test_drop_unclosed_uses_the_timeframe_length(tf, bar_min):
    last = pd.Timestamp("2026-12-10 12:00", tz="UTC")
    df = make_df(end="2026-12-10 12:00")
    inside = last + pd.Timedelta(minutes=bar_min - 1)
    after = last + pd.Timedelta(minutes=bar_min)
    assert len(drop_unclosed(df, tf, inside)) == len(df) - 1
    assert len(drop_unclosed(df, tf, after)) == len(df)


def test_drop_unclosed_unknown_timeframe_changes_nothing():
    df = make_df()
    assert len(
        drop_unclosed(df, "weird", pd.Timestamp("2026-12-10 12:20", tz="UTC"))
    ) == len(df)


def test_drop_unclosed_handles_empty_and_none():
    assert drop_unclosed(None, "1h", pd.Timestamp.now(tz="UTC")) is None
    empty = make_df().iloc[0:0]
    assert drop_unclosed(empty, "1h", pd.Timestamp.now(tz="UTC")).empty


@pytest.mark.asyncio
async def test_fetch_ohlcv_closed_only_flag(client):
    client._utcnow = lambda: pd.Timestamp("2026-12-10 12:20", tz="UTC")
    with patch(
        "utils.exchange._fetch_sync", return_value=make_df(end="2026-12-10 12:00")
    ):
        live = await client.fetch_ohlcv("EUR/USD", "1h", limit=60)
        closed = await client.fetch_ohlcv("EUR/USD", "1h", limit=60, closed_only=True)
    assert live.index[-1] == pd.Timestamp("2026-12-10 12:00", tz="UTC")
    assert closed.index[-1] == pd.Timestamp("2026-12-10 11:00", tz="UTC")
