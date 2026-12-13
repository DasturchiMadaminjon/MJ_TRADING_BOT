"""bot.py: kitob darvozalari (sessiya/killzone, kunlik 2-SL to'xtatgichi, korrelyatsiya),
AI konteksti va sessiya eslatmasi."""

import time
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from tests.test_bot_pipeline import DF, Sig, make_bot, good_item  # noqa: F401


def uzt(hh, mm=0, day=14):
    """Toshkent vaqti (2026-01-14 chorshanba) -> UTC datetime."""
    local = datetime(2026, 1, day, hh, mm, tzinfo=timezone(timedelta(hours=5)))
    return local.astimezone(timezone.utc)


def clock(bot, moment):
    bot._utcnow = lambda: moment
    return bot


def fresh_sig(**over):
    sig = Sig()
    for k, v in over.items():
        setattr(sig, k, v)
    return sig


def pending_row(symbol, direction, hours_ago=1, now=None):
    now = now or uzt(11)
    ts = (now - timedelta(hours=hours_ago)).strftime("%Y-%m-%d %H:%M:%S")
    return (1, symbol, direction, 1.1, 1.09, 1.12, ts)


# ── sessiya ────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_default_config_has_no_session_filter():
    bot = clock(make_bot(), uzt(7))  # Osiyo sessiyasi, lekin filtr o'chiq
    assert (await bot._review_signal("EUR/USD", fresh_sig(), DF))[0] == "ok"


@pytest.mark.asyncio
async def test_asian_session_blocks_forex_before_ai_and_keeps_the_gate_open():
    bot = clock(make_bot(), uzt(7))
    bot.cfg["session"] = {"enabled": True}
    status, reason = await bot._review_signal("EUR/USD", fresh_sig(), DF)
    assert status == "session_blocked" and reason is None
    bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()
    clock(bot, uzt(11))  # London killzone: shu setup endi o'tadi (darvoza sarflanmagan)
    assert (await bot._review_signal("EUR/USD", fresh_sig(), DF))[0] == "ok"


@pytest.mark.asyncio
async def test_killzone_signal_gets_a_session_tag_in_its_reason():
    bot = clock(make_bot(), uzt(11, 5))
    bot.cfg["session"] = {"enabled": True}
    sig = fresh_sig()
    assert (await bot._review_signal("EUR/USD", sig, DF))[0] == "ok"
    assert "London killzone" in sig.reason and sig.reason.startswith("BOS + FVG")


@pytest.mark.asyncio
async def test_crypto_outside_killzone_is_warned_not_blocked():
    bot = clock(make_bot(), uzt(7))
    bot.cfg["session"] = {"enabled": True}
    sig = fresh_sig()
    assert (await bot._review_signal("BTC/USDT", sig, DF))[0] == "ok"
    assert "Osiyo" in sig.reason


@pytest.mark.asyncio
async def test_ai_receives_the_book_context():
    bot = clock(make_bot(), uzt(11))
    bot.cfg["session"] = {"enabled": True}
    bot.bot_state["symbols"] = {"EUR/USD": {"htf_trend": "bullish"}}
    await bot._review_signal("EUR/USD", fresh_sig(), DF)
    sent = bot.telegram.ai.evaluate_trade_signal.await_args.args[0]
    assert "KITOB QOIDALARI" in sent["book_context"]
    assert (
        "bullish" in sent["book_context"] and "London killzone" in sent["book_context"]
    )


# ── kunlik to'xtatgich ─────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_two_losses_today_stop_new_signals_and_notify_once():
    bot = clock(make_bot(), uzt(11))
    bot.db.get_today_signals.return_value = [
        {"result": "LOSS (SL)"},
        {"result": "LOSS"},
    ]
    assert (await bot._review_signal("EUR/USD", fresh_sig(), DF))[0] == "daily_lock"
    assert (await bot._review_signal("BTC/USDT", fresh_sig(), DF))[0] == "daily_lock"
    bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()
    assert bot.telegram.send.await_count == 1
    assert "Kunlik to'xtatgich" in bot.telegram.send.await_args.args[0]


@pytest.mark.asyncio
async def test_notice_is_sent_again_the_next_day():
    bot = clock(make_bot(), uzt(11))
    bot.db.get_today_signals.return_value = [{"result": "LOSS"}] * 2
    await bot._review_signal("EUR/USD", fresh_sig(), DF)
    clock(bot, uzt(11, day=15))
    await bot._review_signal("EUR/USD", fresh_sig(), DF)
    assert bot.telegram.send.await_count == 2


@pytest.mark.asyncio
async def test_one_loss_does_not_stop_trading():
    bot = clock(make_bot(), uzt(11))
    bot.db.get_today_signals.return_value = [{"result": "LOSS"}]
    assert (await bot._review_signal("EUR/USD", fresh_sig(), DF))[0] == "ok"


@pytest.mark.asyncio
async def test_limit_zero_disables_the_stop():
    bot = clock(make_bot(), uzt(11))
    bot.cfg["risk"] = {"max_daily_losses": 0}
    bot.db.get_today_signals.return_value = [{"result": "LOSS"}] * 5
    assert (await bot._review_signal("EUR/USD", fresh_sig(), DF))[0] == "ok"


@pytest.mark.asyncio
async def test_database_failure_does_not_stop_trading():
    bot = clock(make_bot(), uzt(11))
    bot.db.get_today_signals.side_effect = RuntimeError("baza yo'q")
    assert (await bot._review_signal("EUR/USD", fresh_sig(), DF))[0] == "ok"


# ── korrelyatsiya ──────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_similar_pair_in_the_same_direction_is_blocked():
    bot = clock(make_bot(), uzt(11))
    bot.db.get_pending_signals.return_value = [pending_row("EUR/USD", "BUY")]
    status, _ = await bot._review_signal("GBP/USD", fresh_sig(), DF)
    assert status == "correlated"
    bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()


@pytest.mark.asyncio
async def test_opposite_direction_is_allowed():
    bot = clock(make_bot(), uzt(11))
    bot.db.get_pending_signals.return_value = [pending_row("EUR/USD", "BUY")]
    assert (await bot._review_signal("GBP/USD", fresh_sig(direction="sell"), DF))[
        0
    ] == "ok"


@pytest.mark.asyncio
async def test_open_mt5_position_counts_too():
    bot = clock(make_bot(), uzt(11))
    bot.trades.mt5.get_open_positions = MagicMock(
        return_value=[{"symbol": "EURUSD", "type": "BUY"}]
    )
    assert (await bot._review_signal("GBP/USD", fresh_sig(), DF))[0] == "correlated"


@pytest.mark.asyncio
async def test_stale_pending_signal_does_not_block():
    bot = clock(make_bot(), uzt(11))
    bot.db.get_pending_signals.return_value = [
        pending_row("EUR/USD", "BUY", hours_ago=30)
    ]
    assert (await bot._review_signal("GBP/USD", fresh_sig(), DF))[0] == "ok"


@pytest.mark.asyncio
async def test_warn_mode_lets_it_through_and_tells_the_ai():
    bot = clock(make_bot(), uzt(11))
    bot.cfg["risk"] = {"correlation_mode": "warn"}
    bot.db.get_pending_signals.return_value = [pending_row("EUR/USD", "BUY")]
    assert (await bot._review_signal("GBP/USD", fresh_sig(), DF))[0] == "ok"
    sent = bot.telegram.ai.evaluate_trade_signal.await_args.args[0]
    assert "Korrelyatsiya" in sent["book_context"]


@pytest.mark.asyncio
async def test_mt5_failure_does_not_stop_trading():
    bot = clock(make_bot(), uzt(11))
    bot.trades.mt5.get_open_positions = MagicMock(side_effect=RuntimeError("MT5 yo'q"))
    assert (await bot._review_signal("GBP/USD", fresh_sig(), DF))[0] == "ok"


# ── webhook yo'li ham darvozalardan o'tadi ─────────────────────────────────────
@pytest.mark.asyncio
async def test_webhook_signal_is_blocked_in_asian_session():
    bot = clock(make_bot(), uzt(7))
    bot.cfg["session"] = {"enabled": True}
    item = good_item(received_at=time.time())
    assert await bot._process_webhook_item(item) == "blocked"
    bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()
    bot.trades.process_and_send_signal.assert_not_awaited()


@pytest.mark.asyncio
async def test_webhook_signal_gets_book_context_in_killzone():
    bot = clock(make_bot(), uzt(11))
    bot.cfg["session"] = {"enabled": True}
    assert await bot._process_webhook_item(good_item(received_at=time.time())) == "sent"
    sent = bot.telegram.ai.evaluate_trade_signal.await_args.args[0]
    assert "KITOB QOIDALARI" in sent["book_context"]


# ── sessiya eslatmasi ──────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_reminder_is_sent_once_at_killzone_start():
    bot = clock(make_bot(), uzt(10, 2))
    bot.cfg["session"] = {"enabled": True}
    assert await bot._session_reminder_tick() is True
    assert await bot._session_reminder_tick() is False
    assert bot.telegram.send.await_count == 1
    assert "London" in bot.telegram.send.await_args.args[0]


@pytest.mark.asyncio
async def test_no_reminder_when_session_filter_is_off():
    bot = clock(make_bot(), uzt(10, 2))
    assert await bot._session_reminder_tick() is False
    bot.telegram.send.assert_not_awaited()
