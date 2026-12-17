"""utils/exchange._fetch_sync: Yahoo ga bir vaqtda ko'p so'rov yubormaslik va cheklovda
sabr bilan qayta urinish.

Muammo: skaner, monitor va alert tsikllari bir vaqtda ko'p oqimda yuklaydi; har bir oqim
0.5-1.5 s dan keyin darhol qayta urinadi. Yahoo so'rovlarni cheklaganda yfinance
"possibly delisted; no price data found" deb bo'sh javob qaytaradi va tasodifiy tickerlar
yiqiladi (bitta so'rov esa ishlaydi).
"""

import logging
import threading
import time as real_time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pandas as pd

from utils import exchange as ex


def valid_df():
    return pd.DataFrame(
        {"Open": [1.0], "High": [2.0], "Low": [0.5], "Close": [1.5], "Volume": [10]},
        index=[pd.Timestamp.now(tz="UTC")],
    )


def test_concurrent_yahoo_calls_are_capped():
    state = {"now": 0, "max": 0}
    lock = threading.Lock()

    def history(**kw):
        with lock:
            state["now"] += 1
            state["max"] = max(state["max"], state["now"])
        real_time.sleep(0.05)
        with lock:
            state["now"] -= 1
        return valid_df()

    with patch("utils.exchange.yf.Ticker") as T:
        T.return_value.history.side_effect = history
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(
                lambda i: ex._fetch_sync(f"T{i}", "1h", "5d", 10), range(8)))

    assert all(r is not None for r in results)
    assert state["max"] <= ex.YAHOO_MAX_CONCURRENT


def test_retries_back_off_with_growing_pauses_and_eventually_succeed():
    sleeps = []
    with patch("utils.exchange.yf.Ticker") as T:
        T.return_value.history.side_effect = [
            pd.DataFrame(), pd.DataFrame(), pd.DataFrame(), valid_df()]
        with patch("time.sleep", side_effect=sleeps.append):
            out = ex._fetch_sync("USDCHF=X", "1h", "5d", 10)

    assert out is not None and T.return_value.history.call_count == 4
    assert len(sleeps) == 3
    assert sleeps == sorted(sleeps)  # pauza oshib boradi
    assert sleeps[0] >= 1.0 and sleeps[-1] >= 5.0  # Yahoo cheklovi uchun yetarli kutish


def test_pause_between_retries_does_not_hold_the_yahoo_gate(monkeypatch):
    gate = threading.BoundedSemaphore(1)
    monkeypatch.setattr(ex, "_yahoo_gate", gate)
    free_during_sleep = []

    def fake_sleep(_):
        got = gate.acquire(blocking=False)
        free_during_sleep.append(got)
        if got:
            gate.release()

    with patch("utils.exchange.yf.Ticker") as T:
        T.return_value.history.side_effect = [pd.DataFrame(), valid_df()]
        with patch("time.sleep", side_effect=fake_sleep):
            assert ex._fetch_sync("EURUSD=X", "1h", "5d", 10) is not None

    assert free_during_sleep == [True]


def test_giving_up_returns_none_and_reports_the_last_reason(caplog):
    with patch("utils.exchange.yf.Ticker") as T:
        T.return_value.history.side_effect = RuntimeError("Too Many Requests")
        with patch("time.sleep"), caplog.at_level(logging.WARNING, logger="utils.exchange"):
            assert ex._fetch_sync("AUDUSD=X", "15m", "60d", 10) is None

    msg = " ".join(r.getMessage() for r in caplog.records)
    assert "AUDUSD=X" in msg and "Too Many Requests" in msg


def test_giving_up_on_empty_frames_says_so(caplog):
    with patch("utils.exchange.yf.Ticker") as T:
        T.return_value.history.return_value = pd.DataFrame()
        with patch("time.sleep"), caplog.at_level(logging.WARNING, logger="utils.exchange"):
            assert ex._fetch_sync("NZDUSD=X", "1h", "730d", 10) is None

    msg = " ".join(r.getMessage() for r in caplog.records)
    assert "NZDUSD=X" in msg and "bo'sh" in msg


def test_gate_is_released_when_yahoo_raises():
    ex_gate = ex._yahoo_gate
    with patch("utils.exchange.yf.Ticker") as T:
        T.return_value.history.side_effect = RuntimeError("boom")
        with patch("time.sleep"):
            ex._fetch_sync("X=X", "1h", "5d", 10)
    # qulf bo'shatilgan: yana to'liq sig'imda olinadi
    held = [ex_gate.acquire(blocking=False) for _ in range(ex.YAHOO_MAX_CONCURRENT)]
    try:
        assert all(held)
    finally:
        for h in held:
            if h:
                ex_gate.release()


def test_retry_delays_are_configured_for_rate_limits():
    assert ex.RETRY_DELAYS_SEC == (1.0, 3.0, 6.0)
