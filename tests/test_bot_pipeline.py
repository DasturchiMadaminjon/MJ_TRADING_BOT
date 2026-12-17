"""bot.py: signal yo'li (webhook navbati, yangilik bloki, takror to'xtatish, AI xatosi,
genetik optimizator) — cheksiz tsiklsiz, alohida metodlar orqali tekshiriladi."""

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest
import yaml

from bot import GeminiBot
from utils import webhook_queue
from utils.signal_gate import SignalGate


class Sig:
    direction = "buy"
    entry = 1.1
    sl = 1.09
    tp1 = 1.115
    tp2 = 1.125
    tp3 = 1.14
    quality = 80.0
    reason = "BOS + FVG"


def make_bot(ai=(True, "TASDIQLANDI"), news=None):
    bot = object.__new__(GeminiBot)
    bot.cfg = {"symbols": ["EUR/USD", "BTC/USDT"], "timeframe": "1h", "smc": {}}
    bot.bot_state = {"settings": {"ai_review_enabled": True}}
    bot.db = MagicMock()
    bot.db.get_setting.return_value = "GEMINI"
    bot.telegram = MagicMock()
    bot.telegram.send = AsyncMock()
    bot.telegram.ai.evaluate_trade_signal = AsyncMock(return_value=ai)
    bot.trades = MagicMock()
    bot.trades.process_and_send_signal = AsyncMock()
    bot.news = MagicMock()
    bot.news.blocking_events = AsyncMock(return_value=news or [])
    bot.signal_gate = SignalGate(60)
    return bot


@pytest.fixture(autouse=True)
def isolated_queue(tmp_path, monkeypatch):
    monkeypatch.setattr(webhook_queue, "QUEUE_FILE", str(tmp_path / "wq.json"))


@pytest.fixture(autouse=True)
def no_chart():
    with patch("core.indicator.GeminiIndicator.draw_chart_bytes", return_value=b"png"):
        yield


def good_item(**over):
    item = {
        "symbol": "EUR/USD",
        "direction": "buy",
        "entry": 1.1,
        "sl": 1.09,
        "tp1": 1.115,
        "reason": "TV alert",
    }
    item.update(over)
    return item


# ── webhook ───────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_valid_webhook_item_goes_through_ai_then_manager():
    bot = make_bot()
    webhook_queue.push(good_item())
    assert await bot._handle_webhook_batch() == 1
    bot.telegram.ai.evaluate_trade_signal.assert_awaited_once()
    args, kwargs = bot.trades.process_and_send_signal.await_args
    assert args[0] == "EUR/USD"
    assert args[1].direction == "buy" and args[1].sl == 1.09
    assert kwargs["ai_reason"] == "TASDIQLANDI"


@pytest.mark.asyncio
async def test_stale_items_are_dropped_before_the_ai_is_asked():
    bot = make_bot()
    webhook_queue.push(good_item(), now=time.time() - 3600)
    assert await bot._handle_webhook_batch() == 0
    bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()
    bot.trades.process_and_send_signal.assert_not_awaited()


@pytest.mark.asyncio
async def test_symbol_outside_the_config_is_refused(caplog):
    bot = make_bot()
    webhook_queue.push(good_item(symbol="DOGE/USD"))
    assert await bot._handle_webhook_batch() == 0
    bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()
    assert "[WEBHOOK]" in caplog.text


@pytest.mark.asyncio
async def test_panic_mode_leaves_the_queue_untouched():
    bot = make_bot()
    bot.bot_state["panic_request"] = True
    webhook_queue.push(good_item())
    assert await bot._handle_webhook_batch() == 0
    bot.trades.process_and_send_signal.assert_not_awaited()
    assert len(webhook_queue.drain()) == 1


@pytest.mark.asyncio
async def test_ai_rejection_is_escaped_and_never_reaches_the_manager():
    bot = make_bot(ai=(False, "RAD ETILDI <b>x</b>"))
    webhook_queue.push(good_item())
    assert await bot._handle_webhook_batch() == 0
    sent = bot.telegram.send.await_args.args[0]
    assert "&lt;b&gt;" in sent and "<b>x</b>" not in sent
    bot.trades.process_and_send_signal.assert_not_awaited()


@pytest.mark.asyncio
async def test_ai_error_is_not_traded():
    bot = make_bot(ai=(False, "❌ Barcha API kalitlar band."))
    webhook_queue.push(good_item())
    assert await bot._handle_webhook_batch() == 0
    bot.trades.process_and_send_signal.assert_not_awaited()


@pytest.mark.asyncio
async def test_one_failing_item_does_not_stop_the_rest(caplog):
    bot = make_bot()
    bot.trades.process_and_send_signal = AsyncMock(
        side_effect=[RuntimeError("boom"), None]
    )
    webhook_queue.push(good_item())
    webhook_queue.push(good_item(symbol="BTC/USDT", entry=60000, sl=59000, tp1=62000))
    assert await bot._handle_webhook_batch() == 1
    assert bot.trades.process_and_send_signal.await_count == 2
    assert "boom" in caplog.text


# ── signal tekshiruvi (yangilik, takror, AI) ──────────────────────────────────
DF = pd.DataFrame({"close": [1.0] * 5})


@pytest.mark.asyncio
async def test_news_blocks_before_the_ai_is_called_and_keeps_the_gate_open():
    bot = make_bot(news=[{"country": "USD", "event": "NFP", "minutes_to": 10}])
    status, _ = await bot._review_signal("EUR/USD", Sig(), DF)
    assert status == "news_blocked"
    bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()
    bot.news.blocking_events.assert_awaited_with("EUR/USD")
    bot.news.blocking_events.return_value = []
    status, _ = await bot._review_signal("EUR/USD", Sig(), DF)
    assert status == "ok"


@pytest.mark.asyncio
async def test_news_feed_failure_does_not_stop_trading(caplog):
    bot = make_bot()
    bot.news.blocking_events = AsyncMock(side_effect=RuntimeError("feed down"))
    status, _ = await bot._review_signal("EUR/USD", Sig(), DF)
    assert status == "ok"
    assert "feed down" in caplog.text


@pytest.mark.asyncio
async def test_same_setup_is_reviewed_once_per_window():
    bot = make_bot()
    assert (await bot._review_signal("EUR/USD", Sig(), DF))[0] == "ok"
    assert (await bot._review_signal("EUR/USD", Sig(), DF))[0] == "cooldown"
    assert bot.telegram.ai.evaluate_trade_signal.await_count == 1


@pytest.mark.asyncio
async def test_other_symbol_or_direction_is_not_blocked_by_the_gate():
    bot = make_bot()
    assert (await bot._review_signal("EUR/USD", Sig(), DF))[0] == "ok"
    assert (await bot._review_signal("BTC/USDT", Sig(), DF))[0] == "ok"
    sell = Sig()
    sell.direction = "sell"
    assert (await bot._review_signal("EUR/USD", sell, DF))[0] == "ok"


@pytest.mark.asyncio
async def test_ai_rejection_is_announced_once_not_every_scan():
    bot = make_bot(ai=(False, "RAD ETILDI. Trendga qarshi."))
    assert (await bot._review_signal("EUR/USD", Sig(), DF))[0] == "ai_rejected"
    assert (await bot._review_signal("EUR/USD", Sig(), DF))[0] == "cooldown"
    assert bot.telegram.send.await_count == 1
    assert "RAD ETDI" in bot.telegram.send.await_args.args[0]


@pytest.mark.asyncio
async def test_ai_error_releases_the_gate_and_the_notice_is_throttled():
    bot = make_bot(ai=(False, "❌ AI xatoligi: 500"))
    assert (await bot._review_signal("EUR/USD", Sig(), DF))[0] == "ai_error"
    assert (await bot._review_signal("EUR/USD", Sig(), DF))[
        0
    ] == "ai_error"  # gate bo'sh
    assert bot.telegram.ai.evaluate_trade_signal.await_count == 2
    assert bot.telegram.send.await_count == 1  # xabar spam qilinmaydi
    assert "RAD ETDI" not in bot.telegram.send.await_args.args[0]


@pytest.mark.asyncio
async def test_approved_signal_returns_the_escaped_reason():
    bot = make_bot(ai=(True, "TASDIQLANDI <i>RR</i>"))
    status, reason = await bot._review_signal("EUR/USD", Sig(), DF)
    assert status == "ok" and "&lt;i&gt;" in reason


@pytest.mark.asyncio
async def test_review_disabled_skips_the_ai_but_keeps_news_and_gate():
    bot = make_bot()
    bot.bot_state["settings"]["ai_review_enabled"] = False
    status, reason = await bot._review_signal("EUR/USD", Sig(), DF)
    assert status == "ok" and reason is None
    bot.telegram.ai.evaluate_trade_signal.assert_not_awaited()
    assert (await bot._review_signal("EUR/USD", Sig(), DF))[0] == "cooldown"


def test_cooldown_window_follows_config_or_timeframe():
    bot = make_bot()
    assert bot._signal_cooldown_window() == 60  # 1h
    bot.cfg["timeframe"] = "4h"
    assert bot._signal_cooldown_window() == 240
    bot.cfg["smc"]["signal_cooldown_min"] = 45
    assert bot._signal_cooldown_window() == 45


# ── genetik optimizator ───────────────────────────────────────────────────────
def settings_file(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text("smc:\n  min_quality: 75.0\n  swing_len: 5\ntimeframe: 1h\n")
    return str(path)


def evolve_bot(autoapply):
    bot = make_bot()
    bot.cfg["smc"] = {"min_quality": 75.0, "genetic_autoapply": autoapply}
    bot.optimizer = MagicMock()
    bot.optimizer.evolve.return_value = {"min_quality": 72.0}
    return bot


def test_evolution_only_suggests_by_default(tmp_path):
    path = settings_file(tmp_path)
    bot = evolve_bot(autoapply=False)
    decision = bot._apply_evolution([{}] * 100, path)
    assert decision.applied is False
    assert yaml.safe_load(open(path))["smc"]["min_quality"] == 75.0
    assert bot.cfg["smc"]["min_quality"] == 75.0


def test_evolution_with_autoapply_changes_one_key_only(tmp_path):
    path = settings_file(tmp_path)
    bot = evolve_bot(autoapply=True)
    decision = bot._apply_evolution([{}] * 100, path)
    assert decision.applied is True
    data = yaml.safe_load(open(path))
    assert data == {"smc": {"min_quality": 72.0, "swing_len": 5}, "timeframe": "1h"}
    assert bot.cfg["smc"]["min_quality"] == 72.0
