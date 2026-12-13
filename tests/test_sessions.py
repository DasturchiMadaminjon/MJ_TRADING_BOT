"""Sessiya/killzone filtri (WincAlgo-killzone fayli + SMC darslik 'sessiyalar' bo'limi).

Vaqtlar Toshkent (UTC+5) bo'yicha: London killzone 10:00-14:00, NY killzone 17:00-20:00.
Osiyo sessiyasi: katta savdoga kirmaslik. London 'soxta tushlik' (NY dan 1 soat oldin).
"""

from datetime import datetime, timezone

import pytest

from utils.sessions import classify_session, session_verdict


def utc(hh, mm=0):
    """Toshkent soati emas, UTC soati (2026-01-14 chorshanba)."""
    return datetime(2026, 1, 14, hh, mm, tzinfo=timezone.utc)


def uzt(hh, mm=0):
    """Toshkent vaqti -> UTC datetime."""
    total = (hh * 60 + mm - 5 * 60) % (24 * 60)
    return utc(total // 60, total % 60)


CFG_BLOCK = {"session": {"enabled": True}}


class TestClassify:
    @pytest.mark.parametrize(
        "hh,mm,zone",
        [
            (10, 0, "london_killzone"),
            (11, 30, "london_killzone"),
            (13, 59, "london_killzone"),
            (17, 0, "ny_killzone"),
            (19, 59, "ny_killzone"),
            (6, 0, "asian"),
            (9, 59, "asian"),
            (16, 30, "london_lunch"),
            (14, 0, "off_hours"),
            (22, 0, "off_hours"),
            (2, 0, "off_hours"),
        ],
    )
    def test_zone_by_tashkent_time(self, hh, mm, zone):
        assert classify_session(uzt(hh, mm), CFG_BLOCK)["zone"] == zone

    def test_start_is_inclusive_and_end_is_exclusive(self):
        assert classify_session(uzt(14, 0), CFG_BLOCK)["in_killzone"] is False
        assert classify_session(uzt(10, 0), CFG_BLOCK)["in_killzone"] is True

    def test_naive_datetime_is_treated_as_utc(self):
        naive = datetime(2026, 1, 14, 6, 0)  # 06:00 UTC = 11:00 UZT
        assert classify_session(naive, CFG_BLOCK)["zone"] == "london_killzone"

    def test_result_reports_tashkent_clock(self):
        assert classify_session(uzt(11, 5), CFG_BLOCK)["uzt"] == "11:05"

    def test_custom_killzone_overrides_defaults(self):
        cfg = {
            "session": {
                "killzones": [{"name": "my_zone", "start": "20:00", "end": "23:00"}]
            }
        }
        assert classify_session(uzt(21, 0), cfg)["zone"] == "my_zone"
        assert classify_session(uzt(11, 0), cfg)["in_killzone"] is False

    def test_window_wrapping_midnight(self):
        cfg = {
            "session": {
                "killzones": [{"name": "late", "start": "22:00", "end": "02:00"}]
            }
        }
        assert classify_session(uzt(23, 30), cfg)["zone"] == "late"
        assert classify_session(uzt(1, 0), cfg)["zone"] == "late"
        assert classify_session(uzt(3, 0), cfg)["in_killzone"] is False

    def test_garbage_config_falls_back_to_defaults(self):
        cfg = {
            "session": {
                "killzones": [{"name": "x", "start": "yarim kecha", "end": "??"}],
                "utc_offset_hours": "besh",
            }
        }
        assert classify_session(uzt(11, 0), cfg)["zone"] == "london_killzone"

    def test_other_utc_offset(self):
        cfg = {"session": {"utc_offset_hours": 0}}
        assert classify_session(utc(11, 0), cfg)["zone"] == "london_killzone"


class TestVerdict:
    def test_disabled_or_missing_config_allows_everything(self):
        assert session_verdict("EUR/USD", uzt(7), {})[0] is True
        assert (
            session_verdict("EUR/USD", uzt(7), {"session": {"enabled": False}})[0]
            is True
        )

    def test_forex_outside_killzone_is_blocked_with_reason(self):
        ok, zone, note = session_verdict("EUR/USD", uzt(7), CFG_BLOCK)
        assert ok is False
        assert zone == "asian"
        assert "Osiyo" in note

    def test_gold_is_treated_like_forex(self):
        assert session_verdict("XAU/USD", uzt(7), CFG_BLOCK)[0] is False

    def test_forex_inside_killzone_is_allowed(self):
        ok, zone, note = session_verdict("EUR/USD", uzt(11), CFG_BLOCK)
        assert ok is True and zone == "london_killzone"

    def test_lunch_zone_is_blocked_with_fake_zone_warning(self):
        ok, zone, note = session_verdict("GBP/USD", uzt(16, 30), CFG_BLOCK)
        assert ok is False and zone == "london_lunch"
        assert "tushlik" in note.lower()

    @pytest.mark.parametrize(
        "sym", ["BTC/USDT", "ETH/USDT", "SOL/USDT", "AVAX/USD", "XRP/USDT"]
    )
    def test_crypto_is_only_warned_by_default(self, sym):
        ok, zone, note = session_verdict(sym, uzt(7), CFG_BLOCK)
        assert ok is True
        assert note  # ogohlantirish matni bor

    def test_crypto_can_be_blocked_too(self):
        cfg = {"session": {"enabled": True, "crypto_mode": "block"}}
        assert session_verdict("BTC/USDT", uzt(7), cfg)[0] is False

    def test_warn_mode_never_blocks(self):
        cfg = {"session": {"enabled": True, "mode": "warn"}}
        ok, zone, note = session_verdict("EUR/USD", uzt(7), cfg)
        assert ok is True and note

    def test_off_mode_never_blocks_and_stays_silent(self):
        cfg = {"session": {"enabled": True, "mode": "off"}}
        assert session_verdict("EUR/USD", uzt(7), cfg) == (True, "asian", "")

    def test_inside_killzone_has_a_positive_note_only_for_info(self):
        ok, zone, note = session_verdict("EUR/USD", uzt(18), CFG_BLOCK)
        assert ok is True and "NY" in note

    def test_unknown_mode_is_treated_as_block(self):
        cfg = {"session": {"enabled": True, "mode": "ajoyib"}}
        assert session_verdict("EUR/USD", uzt(7), cfg)[0] is False


class TestKillzoneAge:
    def test_minutes_since_zone_start(self):
        from utils.sessions import killzone_age_minutes

        zone, age, local = killzone_age_minutes(uzt(10, 7), CFG_BLOCK)
        assert (zone, age) == ("london_killzone", 7)
        assert local.hour == 10

    def test_outside_killzone_is_none(self):
        from utils.sessions import killzone_age_minutes

        assert killzone_age_minutes(uzt(7), CFG_BLOCK) is None

    def test_wrapping_window_age(self):
        from utils.sessions import killzone_age_minutes

        cfg = {
            "session": {
                "killzones": [{"name": "late", "start": "22:00", "end": "02:00"}]
            }
        }
        assert killzone_age_minutes(uzt(0, 30), cfg)[:2] == ("late", 150)
