"""utils/news.py: yangilik bloki (signal oldidan), instrument bo'yicha filtr,
tarmoq xavfsizligi (timeout, kesh)."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from utils.news import NewsWatcher, symbol_currencies

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def ev(country, minutes, impact="High", title="Event"):
    when = (NOW + timedelta(minutes=minutes)).isoformat()
    return {"country": country, "impact": impact, "event": title, "date": when}


@pytest.fixture
def watcher():
    return NewsWatcher({"telegram": {"bot_token": "test"}})


async def blocked(watcher, symbol, events, **kw):
    with patch.object(NewsWatcher, "fetch_news", return_value=events):
        return await watcher.blocking_events(symbol, now=NOW, **kw)


# ── simvol -> valyutalar ──────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "symbol, expected",
    [
        ("EUR/USD", {"EUR", "USD"}),
        ("USD/JPY", {"USD", "JPY"}),
        ("XAU/USD", {"XAU", "USD"}),
        ("GOLD", {"XAU", "USD"}),
        ("BTC/USDT", {"BTC", "USD"}),
        ("ETHUSDT", {"ETH", "USD"}),
        ("EURUSD", {"EUR", "USD"}),
        ("avax/usd", {"AVAX", "USD"}),
        ("???", {"USD"}),
        ("", {"USD"}),
    ],
)
def test_symbol_currencies(symbol, expected):
    assert symbol_currencies(symbol) == expected


# ── blokni aniqlash ───────────────────────────────────────────────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("symbol", ["XAU/USD", "EUR/USD", "BTC/USDT", "USD/JPY"])
async def test_usd_news_blocks_usd_instruments(watcher, symbol):
    assert await blocked(watcher, symbol, [ev("USD", 20)])


@pytest.mark.asyncio
@pytest.mark.parametrize("symbol", ["EUR/GBP", "GBP/JPY", "AUD/NZD"])
async def test_usd_news_does_not_block_unrelated_pairs(watcher, symbol):
    assert await blocked(watcher, symbol, [ev("USD", 20)]) == []


@pytest.mark.asyncio
async def test_eur_news_blocks_eurusd_but_not_gold_or_usdjpy(watcher):
    events = [ev("EUR", 20)]
    assert await blocked(watcher, "EUR/USD", events)
    assert await blocked(watcher, "XAU/USD", events) == []
    assert await blocked(watcher, "USD/JPY", events) == []


@pytest.mark.asyncio
async def test_global_events_block_everything(watcher):
    assert await blocked(watcher, "USD/JPY", [ev("All", 5)])
    assert await blocked(watcher, "BTC/USDT", [ev("GLOBAL", 5)])


@pytest.mark.asyncio
async def test_window_is_before_30_and_after_15_minutes(watcher):
    assert await blocked(watcher, "EUR/USD", [ev("EUR", 29)])
    assert await blocked(watcher, "EUR/USD", [ev("EUR", 45)]) == []
    assert await blocked(watcher, "EUR/USD", [ev("EUR", -10)])
    assert await blocked(watcher, "EUR/USD", [ev("EUR", -20)]) == []


@pytest.mark.asyncio
async def test_window_is_configurable():
    w = NewsWatcher({"news": {"block_before_min": 10, "block_after_min": 5}})
    assert await blocked(w, "EUR/USD", [ev("EUR", 20)]) == []
    assert await blocked(w, "EUR/USD", [ev("EUR", 8)])
    assert await blocked(w, "EUR/USD", [ev("EUR", -8)]) == []


@pytest.mark.asyncio
async def test_blocking_can_be_switched_off():
    w = NewsWatcher({"news": {"block_signals": False}})
    assert await blocked(w, "EUR/USD", [ev("EUR", 5)]) == []


@pytest.mark.asyncio
async def test_only_high_impact_blocks(watcher):
    events = [
        ev("EUR", 5, impact="Low"),
        ev("EUR", 5, impact="Medium"),
        ev("EUR", 5, impact="Holiday"),
    ]
    assert await blocked(watcher, "EUR/USD", events) == []


@pytest.mark.asyncio
async def test_bad_events_are_ignored_not_fatal(watcher):
    events = [
        {"country": "EUR", "impact": "High", "date": "not-a-date"},
        {"impact": "High"},
        "garbage",
        None,
        ev("EUR", 5),
    ]
    assert len(await blocked(watcher, "EUR/USD", events)) == 1


@pytest.mark.asyncio
async def test_naive_dates_are_treated_as_utc(watcher):
    naive = (NOW + timedelta(minutes=10)).replace(tzinfo=None).isoformat()
    events = [{"country": "EUR", "impact": "High", "event": "X", "date": naive}]
    assert await blocked(watcher, "EUR/USD", events)


@pytest.mark.asyncio
async def test_blocking_is_stateless_unlike_the_notify_once_alert(watcher):
    """Eski xato: bloklash 'bir marta' ishlaydigan ogohlantirish metodiga tayanardi."""
    # check_upcoming_news() haqiqiy soatdan foydalanadi, shuning uchun hodisa ham
    # hozirgi vaqtga nisbatan quriladi (qat'iy NOW emas).
    real_now = datetime.now(timezone.utc)
    events = [
        {
            "country": "EUR",
            "impact": "High",
            "event": "CPI",
            "date": (real_now + timedelta(minutes=10)).isoformat(),
        }
    ]
    with patch.object(NewsWatcher, "fetch_news", return_value=events):
        assert (
            len(await watcher.check_upcoming_news()) == 1
        )  # ogohlantirish iste'mol qilindi
        assert await watcher.check_upcoming_news() == []  # ikkinchi marta bo'sh
        assert len(await watcher.blocking_events("EUR/USD", now=real_now)) == 1
        assert len(await watcher.blocking_events("EUR/USD", now=real_now)) == 1


# ── tarmoq xavfsizligi ────────────────────────────────────────────────────────
def fake_session(status=200, payload=None):
    resp = AsyncMock()
    resp.status = status
    resp.json = AsyncMock(return_value=payload if payload is not None else [])
    session = MagicMock()
    session.get.return_value.__aenter__ = AsyncMock(return_value=resp)
    session.get.return_value.__aexit__ = AsyncMock(return_value=False)
    cs = MagicMock()
    cs.__aenter__ = AsyncMock(return_value=session)
    cs.__aexit__ = AsyncMock(return_value=False)
    return cs, session


@pytest.mark.asyncio
async def test_fetch_uses_a_short_timeout(watcher):
    cs, _ = fake_session()
    with patch("utils.news.aiohttp.ClientSession", return_value=cs) as ctor:
        await watcher.fetch_news()
    timeout = ctor.call_args.kwargs["timeout"]
    assert isinstance(timeout, aiohttp.ClientTimeout)
    assert 0 < timeout.total <= 30


@pytest.mark.asyncio
async def test_fetch_is_cached_between_calls(watcher):
    cs, session = fake_session(payload=[{"event": "A"}])
    with patch("utils.news.aiohttp.ClientSession", return_value=cs):
        first = await watcher.fetch_news()
        second = await watcher.fetch_news()
    assert first == second == [{"event": "A"}]
    assert session.get.call_count == 1


@pytest.mark.asyncio
async def test_cache_expires(watcher):
    clock = [1000.0]
    watcher._clock = lambda: clock[0]
    cs, session = fake_session(payload=[{"event": "A"}])
    with patch("utils.news.aiohttp.ClientSession", return_value=cs):
        await watcher.fetch_news()
        clock[0] += NewsWatcher.CACHE_TTL_SEC + 1
        await watcher.fetch_news()
    assert session.get.call_count == 2


@pytest.mark.asyncio
async def test_failure_returns_last_good_data_and_backs_off(watcher):
    clock = [1000.0]
    watcher._clock = lambda: clock[0]
    good_cs, _ = fake_session(payload=[{"event": "A"}])
    bad_cs, bad_session = fake_session(status=429)
    with patch("utils.news.aiohttp.ClientSession", return_value=good_cs):
        await watcher.fetch_news()
    clock[0] += NewsWatcher.CACHE_TTL_SEC + 1
    with patch("utils.news.aiohttp.ClientSession", return_value=bad_cs):
        assert await watcher.fetch_news() == [{"event": "A"}]  # eskirgan, lekin bor
        clock[0] += 5
        assert await watcher.fetch_news() == [{"event": "A"}]
    assert bad_session.get.call_count == 1  # 429 dan keyin darhol qayta urinmaydi


@pytest.mark.asyncio
async def test_failure_without_previous_data_is_empty(watcher):
    cs, _ = fake_session(status=500)
    with patch("utils.news.aiohttp.ClientSession", return_value=cs):
        assert await watcher.fetch_news() == []
