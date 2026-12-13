"""utils/webhook_guard.py: webhook sirini tekshirish, signalni validatsiya qilish,
eskirgan signalni aniqlash. Tashqaridan kelgan har qanday ma'lumot - ishonchsiz."""

import math

import pytest

from utils import webhook_guard as wg

SYMBOLS = ["EUR/USD", "XAU/USD", "BTC/USDT"]
GOOD_BUY = {
    "symbol": "EUR/USD",
    "direction": "buy",
    "entry": 1.1000,
    "sl": 1.0950,
    "tp1": 1.1075,
    "tp2": 1.1125,
    "tp3": 1.1200,
    "reason": "TradingView",
}


def make(**changes):
    data = dict(GOOD_BUY)
    data.update(changes)
    return data


# ── sir tekshiruvi ────────────────────────────────────────────────────────────
def test_secret_must_match_exactly():
    assert wg.secret_matches("abc123", "abc123") is True
    assert wg.secret_matches("abc124", "abc123") is False


def test_empty_expected_secret_never_matches():
    """Sir sozlanmagan bo'lsa, bo'sh sir ham o'tmasligi kerak (fail-closed)."""
    assert wg.secret_matches("", "") is False
    assert wg.secret_matches(None, "") is False
    assert wg.secret_matches("x", "") is False


def test_missing_or_non_string_provided_secret_is_rejected():
    assert wg.secret_matches(None, "abc") is False
    assert wg.secret_matches("", "abc") is False
    assert wg.secret_matches(12345, "12345") is True  # raqam sifatida kelsa ham
    assert wg.secret_matches({"a": 1}, "abc") is False


# ── signal validatsiyasi ──────────────────────────────────────────────────────
def test_valid_buy_is_normalised():
    clean = wg.validate_signal(make(symbol=" eur/usd ", direction="BUY"), SYMBOLS)
    assert clean["symbol"] == "EUR/USD"
    assert clean["direction"] == "buy"
    assert clean["entry"] == pytest.approx(1.1)
    assert set(clean) == {
        "symbol",
        "direction",
        "entry",
        "sl",
        "tp1",
        "tp2",
        "tp3",
        "reason",
    }


def test_valid_sell_passes():
    data = make(direction="sell", entry=1.1, sl=1.105, tp1=1.0925, tp2=1.09, tp3=1.08)
    assert wg.validate_signal(data, SYMBOLS)["direction"] == "sell"


def test_tp_alias_and_missing_tp2_tp3_fall_back_to_tp1():
    data = {"symbol": "XAU/USD", "direction": "buy", "entry": 2000.0, "sl": 1990.0}
    data["tp"] = 2020.0
    clean = wg.validate_signal(data, SYMBOLS)
    assert clean["tp1"] == clean["tp2"] == clean["tp3"] == 2020.0


def test_unknown_symbol_is_rejected():
    with pytest.raises(wg.WebhookError, match="symbol"):
        wg.validate_signal(make(symbol="DOGE/USD"), SYMBOLS)


def test_symbol_must_be_a_string():
    with pytest.raises(wg.WebhookError):
        wg.validate_signal(make(symbol=["EUR/USD"]), SYMBOLS)


def test_empty_allowed_symbols_rejects_everything():
    with pytest.raises(wg.WebhookError):
        wg.validate_signal(make(), [])


@pytest.mark.parametrize("direction", ["", "hold", None, 1, "buy;sell"])
def test_bad_direction_is_rejected(direction):
    with pytest.raises(wg.WebhookError, match="direction"):
        wg.validate_signal(make(direction=direction), SYMBOLS)


@pytest.mark.parametrize("bad", ["abc", None, 0, -1.0, math.nan, math.inf, True])
def test_bad_prices_are_rejected(bad):
    for field in ("entry", "sl", "tp1"):
        with pytest.raises(wg.WebhookError):
            wg.validate_signal(make(**{field: bad}), SYMBOLS)


def test_missing_stop_loss_is_rejected():
    data = make()
    del data["sl"]
    with pytest.raises(wg.WebhookError, match="sl"):
        wg.validate_signal(data, SYMBOLS)


def test_buy_with_stop_above_entry_is_rejected():
    with pytest.raises(wg.WebhookError, match="sl"):
        wg.validate_signal(make(sl=1.2), SYMBOLS)


def test_buy_with_target_below_entry_is_rejected():
    with pytest.raises(wg.WebhookError, match="tp1"):
        wg.validate_signal(make(tp1=1.0), SYMBOLS)


def test_sell_with_stop_below_entry_is_rejected():
    with pytest.raises(wg.WebhookError, match="sl"):
        wg.validate_signal(make(direction="sell", sl=1.09, tp1=1.0), SYMBOLS)


def test_target_on_wrong_side_in_tp2_is_rejected():
    with pytest.raises(wg.WebhookError, match="tp2"):
        wg.validate_signal(make(tp2=1.0), SYMBOLS)


def test_non_dict_payload_is_rejected():
    for payload in (None, [], "text", 5):
        with pytest.raises(wg.WebhookError):
            wg.validate_signal(payload, SYMBOLS)


def test_reason_is_cleaned_escaped_and_truncated():
    dirty = "<b>x</b>\x00\x1b[31m" + "A" * 500
    clean = wg.validate_signal(make(reason=dirty), SYMBOLS)["reason"]
    assert "<b>" not in clean and "\x00" not in clean and "\x1b" not in clean
    assert len(clean) <= 200


def test_unknown_extra_fields_are_dropped():
    clean = wg.validate_signal(make(secret="xyz", is_admin=True, cmd="rm"), SYMBOLS)
    assert "secret" not in clean and "is_admin" not in clean and "cmd" not in clean


# ── eskirgan signal ───────────────────────────────────────────────────────────
def test_fresh_signal_is_not_stale():
    assert wg.is_stale(1000.0, now=1100.0, max_age_sec=300) is False


def test_old_signal_is_stale():
    assert wg.is_stale(1000.0, now=1400.0, max_age_sec=300) is True


@pytest.mark.parametrize("received", [None, "x", "", {}])
def test_signal_without_a_timestamp_is_stale(received):
    assert wg.is_stale(received, now=1000.0, max_age_sec=300) is True


def test_future_timestamp_is_stale():
    """Soat noto'g'ri yoki soxta vaqt: kelajakdagi vaqt ishonchli emas."""
    assert wg.is_stale(5000.0, now=1000.0, max_age_sec=300) is True
