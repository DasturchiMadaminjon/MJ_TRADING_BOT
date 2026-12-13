"""Price alert: daraja KESIB o'tilganda ishlaydi (soya, gap), faqat yaqinlik emas."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pandas as pd

from bot import GeminiBot

T0 = pd.Timestamp("2026-01-05 10:00:00", tz="UTC")


def minute_bars(rows, start=T0):
    """rows: [(high, low, close), ...] 1 daqiqalik shamlar."""
    idx = pd.date_range(start, periods=len(rows), freq="1min")
    return pd.DataFrame(rows, columns=["high", "low", "close"], index=idx)


class Feed:
    """Har chaqiruvda navbatdagi DataFrame ni qaytaradi."""

    def __init__(self, *frames):
        self.frames = list(frames)
        self.calls = []

    async def fetch_ohlcv(self, symbol, tf, limit=300, **kw):
        self.calls.append((symbol, tf))
        f = self.frames.pop(0)
        if isinstance(f, Exception):
            raise f
        return f


def make_bot(feed, alerts, state_price=0.0):
    bot = GeminiBot.__new__(GeminiBot)
    bot.exchange = feed
    bot.telegram = MagicMock()
    bot.telegram.send = AsyncMock()
    bot.telegram.price_alerts = alerts
    bot.bot_state = {"symbols": {"XAU/USD": {"price": state_price}}}
    return bot


def sent_texts(bot):
    return [c.args[0] for c in bot.telegram.send.await_args_list]


ALERT = ("XAU/USD", 4000.0, "↔️ any")


def run(bot, now):
    asyncio.run(bot._check_price_alerts(now=now))


def test_no_trigger_while_price_stays_on_one_side():
    feed = Feed(
        minute_bars([(3951, 3949, 3950)]),
        minute_bars([(3955, 3948, 3952)], T0 + pd.Timedelta("1min")),
    )
    bot = make_bot(feed, {1: [ALERT]})
    run(bot, T0 + pd.Timedelta("30s"))
    run(bot, T0 + pd.Timedelta("90s"))
    assert bot.telegram.send.await_count == 0
    assert bot.telegram.price_alerts[1] == [ALERT]


def test_intrabar_wick_through_level_triggers_even_if_close_is_back_below():
    first = minute_bars([(3951, 3949, 3950)])
    second = minute_bars(
        [(3951, 3949, 3950), (4003, 3950, 3951)]
    )  # 2-sham high 4003 >= 4000
    bot = make_bot(Feed(first, second), {1: [ALERT]})
    run(bot, T0 + pd.Timedelta("30s"))
    run(bot, T0 + pd.Timedelta("100s"))
    assert bot.telegram.send.await_count == 1
    assert bot.telegram.price_alerts[1] == []


def test_gap_over_the_level_triggers_outside_the_old_tolerance_band():
    first = minute_bars([(3991, 3989, 3990)])
    second = minute_bars(
        [(3991, 3989, 3990), (4012, 4009, 4010)]
    )  # 0.25% narida: eski 0.1% oynadan tashqarida
    bot = make_bot(Feed(first, second), {1: [ALERT]})
    run(bot, T0 + pd.Timedelta("30s"))
    run(bot, T0 + pd.Timedelta("100s"))
    assert bot.telegram.send.await_count == 1


def test_alert_set_above_price_triggers_when_low_reaches_level():
    alert = ("XAU/USD", 4000.0, "↔️ any")
    first = minute_bars([(4011, 4009, 4010)])
    second = minute_bars([(4011, 4009, 4010), (4010, 3999, 4005)])
    bot = make_bot(Feed(first, second), {1: [alert]})
    run(bot, T0 + pd.Timedelta("30s"))
    run(bot, T0 + pd.Timedelta("100s"))
    assert bot.telegram.send.await_count == 1


def test_first_observation_within_tolerance_triggers_like_before():
    bot = make_bot(Feed(minute_bars([(4002, 3999, 4001)])), {1: [ALERT]})
    run(bot, T0 + pd.Timedelta("30s"))
    assert bot.telegram.send.await_count == 1


def test_message_goes_to_the_owner_once_and_names_the_symbol():
    first = minute_bars([(3951, 3949, 3950)])
    second = minute_bars([(4005, 3950, 4004)], T0 + pd.Timedelta("1min"))
    third = minute_bars([(4010, 4000, 4008)], T0 + pd.Timedelta("2min"))
    bot = make_bot(Feed(first, second, third), {7: [ALERT]})
    run(bot, T0 + pd.Timedelta("30s"))
    run(bot, T0 + pd.Timedelta("100s"))
    run(bot, T0 + pd.Timedelta("160s"))
    assert bot.telegram.send.await_count == 1
    assert bot.telegram.send.await_args.kwargs["cid"] == 7
    assert "XAU/USD" in sent_texts(bot)[0]


def test_exchange_error_falls_back_to_scanner_price():
    bot = make_bot(Feed(RuntimeError("tarmoq")), {1: [ALERT]}, state_price=4001.0)
    run(bot, T0 + pd.Timedelta("30s"))
    assert bot.telegram.send.await_count == 1


def test_no_price_anywhere_keeps_alert_and_does_not_crash():
    bot = make_bot(Feed(RuntimeError("tarmoq")), {1: [ALERT]}, state_price=0.0)
    run(bot, T0 + pd.Timedelta("30s"))
    assert bot.telegram.send.await_count == 0
    assert bot.telegram.price_alerts[1] == [ALERT]


def test_one_bad_alert_does_not_block_the_rest():
    bad = ("NOPE/USD", 1.0, "↔️ any")
    feed = Feed(RuntimeError("yo'q instrument"), minute_bars([(4002, 3999, 4001)]))
    bot = make_bot(feed, {1: [bad, ALERT]})
    run(bot, T0 + pd.Timedelta("30s"))
    assert bot.telegram.send.await_count == 1
    assert bot.telegram.price_alerts[1] == [bad]


def test_alert_state_is_dropped_when_alert_removed():
    bot = make_bot(Feed(minute_bars([(3951, 3949, 3950)])), {1: [ALERT]})
    run(bot, T0 + pd.Timedelta("30s"))
    bot.telegram.price_alerts[1] = []
    bot.exchange = Feed()
    run(bot, T0 + pd.Timedelta("90s"))
    assert bot._alert_state == {}
