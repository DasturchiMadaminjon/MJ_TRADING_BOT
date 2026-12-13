"""Intizom qoidalari (SMC darslik: risk boshqaruvi va psixologiya bo'limlari).

* Kuniga 2 ta Stop-Loss bo'lsa savdoni TO'XTAT, sababini jurnalga yoz.
* O'xshash (korrelyatsiyali) juftliklarni (EURUSD va GBPUSD) birga ochma.
"""

from datetime import datetime, timedelta, timezone

import pytest

from utils.discipline import (
    correlation_verdict,
    count_losses,
    currency_exposure,
    daily_lock_verdict,
    find_correlated,
    open_exposures,
)

NOW = datetime(2026, 1, 14, 12, 0, tzinfo=timezone.utc)


def row(result):
    return {"symbol": "EUR/USD", "result": result}


class TestLossCount:
    def test_counts_only_losses(self):
        rows = [
            row("LOSS (SL)"),
            row("LOSS"),
            row("WIN (TP1)"),
            row("SKIP"),
            row("PENDING"),
            row(None),
        ]
        assert count_losses(rows) == 2

    def test_sl_word_counts_too(self):
        assert count_losses([row("sl"), row("SL")]) == 2

    @pytest.mark.parametrize("junk", [None, "x", 5, object(), {"a": 1}])
    def test_non_list_is_zero(self, junk):
        assert count_losses(junk) == 0

    def test_rows_without_result_key_are_ignored(self):
        assert count_losses([{"symbol": "X"}, "matn", None]) == 0


class TestDailyLock:
    def test_two_losses_lock_trading_by_default(self):
        locked, losses, note = daily_lock_verdict([row("LOSS (SL)"), row("LOSS")], {})
        assert locked is True and losses == 2
        assert "2" in note and "jurnal" in note.lower()

    def test_one_loss_is_fine(self):
        locked, losses, note = daily_lock_verdict([row("LOSS (SL)")], {})
        assert (locked, losses, note) == (False, 1, "")

    def test_limit_is_configurable(self):
        cfg = {"risk": {"max_daily_losses": 3}}
        assert daily_lock_verdict([row("LOSS")] * 2, cfg)[0] is False
        assert daily_lock_verdict([row("LOSS")] * 3, cfg)[0] is True

    def test_zero_turns_the_rule_off(self):
        cfg = {"risk": {"max_daily_losses": 0}}
        assert daily_lock_verdict([row("LOSS")] * 9, cfg)[0] is False

    @pytest.mark.parametrize("bad", ["ko'p", -1, None, float("nan")])
    def test_garbage_limit_falls_back_to_two(self, bad):
        cfg = {"risk": {"max_daily_losses": bad}}
        assert daily_lock_verdict([row("LOSS")] * 2, cfg)[0] is True

    def test_no_data_does_not_lock(self):
        assert daily_lock_verdict(None, {})[0] is False
        assert daily_lock_verdict([], {})[0] is False


class TestExposure:
    @pytest.mark.parametrize(
        "symbol,direction,expected",
        [
            ("EUR/USD", "buy", {"EUR": 1, "USD": -1}),
            ("EUR/USD", "sell", {"EUR": -1, "USD": 1}),
            ("EURUSD", "buy", {"EUR": 1, "USD": -1}),
            ("EURUSD.m", "buy", {"EUR": 1, "USD": -1}),
            ("USD/JPY", "buy", {"USD": 1, "JPY": -1}),
            ("XAU/USD", "buy", {"XAU": 1, "USD": -1}),
            ("BTC/USDT", "buy", {"CRYPTO": 1}),
            ("AVAX/USD", "sell", {"CRYPTO": -1}),
        ],
    )
    def test_net_currency_exposure(self, symbol, direction, expected):
        assert currency_exposure(symbol, direction) == expected

    def test_unknown_symbol_has_its_own_factor(self):
        assert currency_exposure("FOO", "buy") == {"FOO": 1}


class TestCorrelation:
    def test_eurusd_and_gbpusd_same_side_conflict(self):
        hit = find_correlated("GBP/USD", "buy", [("EUR/USD", "buy")])
        assert hit is not None
        assert hit["symbol"] == "EUR/USD" and "USD" in hit["shared"]

    def test_opposite_direction_on_similar_pair_is_a_hedge(self):
        assert find_correlated("GBP/USD", "sell", [("EUR/USD", "buy")]) is None

    def test_usd_short_via_other_pair_conflicts(self):
        assert find_correlated("USD/CHF", "sell", [("EUR/USD", "buy")]) is not None

    def test_usd_long_and_usd_short_do_not_conflict(self):
        assert find_correlated("USD/JPY", "buy", [("EUR/USD", "buy")]) is None

    def test_crypto_pairs_are_one_group(self):
        assert find_correlated("ETH/USDT", "buy", [("BTC/USDT", "buy")]) is not None
        assert find_correlated("ETH/USDT", "sell", [("BTC/USDT", "buy")]) is None

    def test_crypto_does_not_block_forex(self):
        assert find_correlated("EUR/USD", "buy", [("BTC/USDT", "buy")]) is None

    def test_gold_and_eurusd_share_usd_side(self):
        assert find_correlated("XAU/USD", "buy", [("EUR/USD", "buy")]) is not None

    def test_same_symbol_same_direction_is_a_conflict(self):
        assert find_correlated("EUR/USD", "buy", [("EUR/USD", "buy")]) is not None

    def test_unrelated_pairs_are_fine(self):
        assert find_correlated("EUR/GBP", "buy", [("USD/JPY", "sell")]) is None

    def test_nothing_open_is_fine(self):
        assert find_correlated("EUR/USD", "buy", []) is None


class TestOpenExposures:
    def _pending(self, symbol, direction, age_h):
        ts = (NOW - timedelta(hours=age_h)).strftime("%Y-%m-%d %H:%M:%S")
        return (1, symbol, direction, 1.1, 1.09, 1.12, ts)

    def test_recent_pending_signals_count(self):
        out = open_exposures([self._pending("EUR/USD", "BUY", 2)], [], 24, now=NOW)
        assert out == [("EUR/USD", "buy")]

    def test_stale_pending_signals_are_ignored(self):
        assert (
            open_exposures([self._pending("EUR/USD", "BUY", 48)], [], 24, now=NOW) == []
        )

    def test_mt5_positions_count_regardless_of_age(self):
        pos = [{"symbol": "GBPUSD", "type": "SELL"}]
        assert open_exposures([], pos, 24, now=NOW) == [("GBPUSD", "sell")]

    def test_unparseable_timestamp_is_kept_to_stay_safe(self):
        row_ = (1, "EUR/USD", "BUY", 1.1, 1.09, 1.12, "kecha")
        assert open_exposures([row_], [], 24, now=NOW) == [("EUR/USD", "buy")]

    def test_garbage_input_gives_empty(self):
        assert open_exposures(None, None, 24, now=NOW) == []
        assert open_exposures([None, (1,), "x"], [None, {"a": 1}], 24, now=NOW) == []


class TestCorrelationVerdict:
    OPEN = [("EUR/USD", "buy")]

    def test_block_is_the_default(self):
        ok, note = correlation_verdict("GBP/USD", "buy", self.OPEN, {})
        assert ok is False
        assert "EUR/USD" in note and "USD" in note

    def test_warn_mode_allows_with_note(self):
        cfg = {"risk": {"correlation_mode": "warn"}}
        ok, note = correlation_verdict("GBP/USD", "buy", self.OPEN, cfg)
        assert ok is True and "EUR/USD" in note

    def test_off_mode_is_silent(self):
        cfg = {"risk": {"correlation_mode": "off"}}
        assert correlation_verdict("GBP/USD", "buy", self.OPEN, cfg) == (True, "")

    def test_no_conflict_is_silent(self):
        assert correlation_verdict("USD/JPY", "buy", self.OPEN, {}) == (True, "")

    def test_unknown_mode_is_treated_as_block(self):
        cfg = {"risk": {"correlation_mode": "ajoyib"}}
        assert correlation_verdict("GBP/USD", "buy", self.OPEN, cfg)[0] is False
