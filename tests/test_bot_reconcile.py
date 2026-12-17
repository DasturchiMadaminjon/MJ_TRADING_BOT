"""bot.py: PENDING signalni MT5 dagi haqiqiy natija bilan yopish (SL qo'lda o'zgartirilgan holat).

Foydalanuvchi holati: EUR/USD SELL signal, yangilikdan keyin SL qo'lda siljitildi, bitim
MT5 da zarar bilan yopildi — lekin bot signalni ⏳ PENDING deb ko'rsatib turdi.
"""

import asyncio
import threading
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pandas as pd
import pytest

from bot import GeminiBot
from utils.database import DatabaseManager
from utils.signal_reconcile import ClosedPosition

SIG_TIME = "2026-12-17 06:56:00"
SIG_EPOCH = datetime(2026, 12, 17, 6, 56, tzinfo=timezone.utc).timestamp()
H = 3600


class FakeMT5Client:
    def __init__(self, positions, offset=0):
        self.positions = positions
        self.offset = offset
        self.calls = 0

    def get_closed_positions(self, days=4):
        self.calls += 1
        return self.positions

    def get_server_utc_offset(self, symbol):
        return self.offset


def pos(pid=501, side="SELL", symbol="EURUSD", open_off=300, open_price=1.0680,
        close_price=1.0702, pnl=-2.27):
    return ClosedPosition(pid, symbol, side, SIG_EPOCH + open_off, open_price,
                          SIG_EPOCH + 3 * H, close_price, pnl, 0.01)


@pytest.fixture
def make_bot(tmp_path):
    def _make(positions, offset=0):
        db = DatabaseManager(str(tmp_path / "bot.db"))
        db.add_signal("2026-12-17 06:56", "EUR/USD", "SELL", 1.0678, 1.0745, 1.0610,
                      75, "t", sig_hash="h1")
        db._execute_query("UPDATE signals SET timestamp = ?", (SIG_TIME,))
        bot = GeminiBot.__new__(GeminiBot)
        bot.db = db
        bot.telegram = AsyncMock()
        bot.client = FakeMT5Client(positions, offset)
        bot.trades = MagicMock()
        bot.trades.mt5 = bot.client
        bot.bot_state = {"terminal": {"balance": 700.0}, "loss_streak": 0}
        bot.lock = threading.Lock()
        bot.cfg = {"tp": {"tp1_mult": 1.5}, "trend": {"risk_perc": 1.0}}
        return bot

    return _make


def result_of(bot):
    return bot.db._execute_query(
        "SELECT result, realized_pnl, mt5_ticket FROM signals WHERE id = 1", (), is_fetch=True
    )[0]


@pytest.mark.asyncio
async def test_manual_sl_loss_closes_the_pending_signal(make_bot, monkeypatch):
    bot = make_bot([pos()])
    monkeypatch.setattr("bot.save_state", MagicMock())

    n = await bot._reconcile_signals_with_mt5()

    assert n == 1
    res, r, ticket = result_of(bot)
    assert res == "LOSS (MT5)" and ticket == 501
    assert r == pytest.approx(-0.33, abs=0.01)
    bot.telegram.send.assert_awaited_once()
    text = bot.telegram.send.await_args.args[0]
    assert "EUR/USD" in text and "MT5" in text
    bot.trades.handle_loss.assert_called_once()


@pytest.mark.asyncio
async def test_second_run_is_idempotent(make_bot, monkeypatch):
    bot = make_bot([pos()])
    monkeypatch.setattr("bot.save_state", MagicMock())
    await bot._reconcile_signals_with_mt5()
    n = await bot._reconcile_signals_with_mt5()
    assert n == 0
    assert bot.telegram.send.await_count == 1
    assert len(bot.db.get_history()) == 1


@pytest.mark.asyncio
async def test_no_matching_trade_leaves_signal_pending(make_bot):
    bot = make_bot([pos(side="BUY"), pos(pid=2, symbol="GBPUSD")])
    assert await bot._reconcile_signals_with_mt5() == 0
    assert result_of(bot)[0] == "PENDING"
    bot.telegram.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_mt5_disconnected_is_a_noop(make_bot):
    bot = make_bot(None)
    assert await bot._reconcile_signals_with_mt5() == 0
    assert result_of(bot)[0] == "PENDING"


@pytest.mark.asyncio
async def test_no_pending_signals_skips_mt5_calls(make_bot):
    bot = make_bot([pos()])
    bot.db._execute_query("UPDATE signals SET result = 'SKIP'")
    assert await bot._reconcile_signals_with_mt5() == 0
    assert bot.client.calls == 0


@pytest.mark.asyncio
async def test_win_does_not_count_as_loss_streak(make_bot, monkeypatch):
    bot = make_bot([pos(close_price=1.0610, pnl=6.8)])
    monkeypatch.setattr("bot.save_state", MagicMock())
    await bot._reconcile_signals_with_mt5()
    assert result_of(bot)[0] == "WIN (MT5)"
    bot.trades.handle_win.assert_called_once()
    bot.trades.handle_loss.assert_not_called()


@pytest.mark.asyncio
async def test_server_clock_offset_is_respected(make_bot, monkeypatch):
    # broker serveri UTC+2; bitim signaldan 5 daqiqa keyin ochilgan, deal vaqti 2 soat oldinda
    p = pos(open_off=300 + 2 * H)
    bot = make_bot([p], offset=2 * H)
    monkeypatch.setattr("bot.save_state", MagicMock())
    assert await bot._reconcile_signals_with_mt5() == 1


@pytest.mark.asyncio
async def test_monitor_loop_reconciles_before_virtual_check(make_bot, monkeypatch):
    """Narx asl SL/TP ga tegmagan bo'lsa ham (virtual monitor ko'rmaydi), MT5 natijasi olinadi."""
    bot = make_bot([pos()])
    monkeypatch.setattr("bot.save_state", MagicMock())
    bot.exchange = MagicMock()

    async def flat_prices(symbol, tf, limit):
        idx = pd.date_range("2026-12-17 07:00", periods=3, freq="15min", tz="UTC")
        return pd.DataFrame({"high": [1.0690] * 3, "low": [1.0670] * 3,
                             "close": [1.0680] * 3}, index=idx)

    bot.exchange.fetch_ohlcv.side_effect = flat_prices
    bot.bot_state["panic_request"] = False
    bot.telegram.price_alerts = {}
    bot.telegram.onboarding_done = set()
    bot.trades._sent_signals = {}

    async def stop(_):
        raise asyncio.CancelledError

    monkeypatch.setattr("asyncio.sleep", stop)
    with pytest.raises(asyncio.CancelledError):
        await bot._monitor_loop()

    assert result_of(bot)[0] == "LOSS (MT5)"


@pytest.mark.asyncio
async def test_monitor_logs_when_price_data_is_missing(make_bot, monkeypatch, caplog):
    """Narx olinmasa (Yahoo bo'sh javob) signal PENDING qoladi — endi buning sababi logda ko'rinadi."""
    import logging

    bot = make_bot([])
    bot.exchange = MagicMock()

    async def no_data(symbol, tf, limit):
        return None

    bot.exchange.fetch_ohlcv.side_effect = no_data
    bot.bot_state["panic_request"] = False
    bot.telegram.price_alerts = {}
    bot.telegram.onboarding_done = set()
    bot.trades._sent_signals = {}

    async def stop(_):
        raise asyncio.CancelledError

    monkeypatch.setattr("asyncio.sleep", stop)
    with caplog.at_level(logging.WARNING), pytest.raises(asyncio.CancelledError):
        await bot._monitor_loop()

    msgs = " ".join(r.getMessage() for r in caplog.records)
    assert "EUR/USD" in msgs and "narx olinmadi" in msgs
    assert result_of(bot)[0] == "PENDING"
