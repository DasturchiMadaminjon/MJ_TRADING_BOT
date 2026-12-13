"""utils/signal_gate.py: bir xil setup AI ga va Telegramga qayta-qayta yuborilmasin."""

from datetime import datetime, timedelta, timezone

from utils.signal_gate import SignalGate

T0 = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def test_first_signal_passes_and_repeat_is_blocked_inside_the_window():
    gate = SignalGate(window_min=60)
    assert gate.allow("BTC/USDT", "sell", now=T0) is True
    assert gate.allow("BTC/USDT", "sell", now=T0 + timedelta(minutes=3)) is False
    assert gate.allow("BTC/USDT", "sell", now=T0 + timedelta(minutes=59)) is False


def test_signal_passes_again_after_the_window():
    gate = SignalGate(window_min=60)
    gate.allow("BTC/USDT", "sell", now=T0)
    assert gate.allow("BTC/USDT", "sell", now=T0 + timedelta(minutes=60)) is True


def test_other_direction_or_symbol_is_independent():
    gate = SignalGate(window_min=60)
    gate.allow("BTC/USDT", "sell", now=T0)
    assert gate.allow("BTC/USDT", "buy", now=T0) is True
    assert gate.allow("ETH/USDT", "sell", now=T0) is True


def test_direction_is_case_insensitive():
    gate = SignalGate(window_min=60)
    gate.allow("EUR/USD", "BUY", now=T0)
    assert gate.allow("EUR/USD", "buy", now=T0 + timedelta(minutes=1)) is False


def test_release_lets_a_failed_attempt_retry():
    gate = SignalGate(window_min=60)
    assert gate.allow("EUR/USD", "buy", now=T0) is True
    gate.release("EUR/USD", "buy")
    assert gate.allow("EUR/USD", "buy", now=T0 + timedelta(minutes=1)) is True


def test_release_of_unknown_key_is_harmless():
    SignalGate().release("X", "buy")


def test_memory_stays_bounded():
    gate = SignalGate(window_min=60)
    for i in range(500):
        gate.allow(f"SYM{i}", "buy", now=T0 + timedelta(hours=i * 3))
    assert len(gate._seen) < 5


def test_window_for_timeframe_never_below_30_minutes():
    assert SignalGate.window_for_timeframe("1h") == 60
    assert SignalGate.window_for_timeframe("4h") == 240
    assert SignalGate.window_for_timeframe("15m") == 30
    assert SignalGate.window_for_timeframe("5m") == 30
    assert SignalGate.window_for_timeframe("weird") == 60
