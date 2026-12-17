"""Sessiya oldidan tekshiruv ro'yxati (psixologiya bo'limi) va AI uchun kitob qoidalari matni."""

from datetime import datetime, timedelta, timezone

from utils.checklist import ai_book_context, due_reminder, pre_session_text


def uzt(hh, mm=0, day=14):
    """Toshkent vaqti (2026-01 chorshanba=14) -> UTC datetime."""
    local = datetime(2026, 1, day, hh, mm, tzinfo=timezone(timedelta(hours=5)))
    return local.astimezone(timezone.utc)


CFG = {"session": {"enabled": True}}


class TestDueReminder:
    def test_reminder_at_killzone_start(self):
        assert due_reminder(uzt(10, 2), CFG, {}) == ("london_killzone", "2026-01-14")
        assert due_reminder(uzt(17, 5), CFG, {}) == ("ny_killzone", "2026-01-14")

    def test_only_once_per_day_and_zone(self):
        last = {"london_killzone": "2026-01-14"}
        assert due_reminder(uzt(10, 3), CFG, last) is None
        assert due_reminder(uzt(17, 3), CFG, last) == ("ny_killzone", "2026-01-14")

    def test_next_day_sends_again(self):
        last = {"london_killzone": "2026-01-14"}
        assert due_reminder(uzt(10, 2, day=15), CFG, last) == (
            "london_killzone",
            "2026-01-15",
        )

    def test_not_after_the_first_minutes(self):
        assert due_reminder(uzt(10, 40), CFG, {}) is None
        assert due_reminder(uzt(11, 30), CFG, {}) is None

    def test_window_is_configurable(self):
        cfg = {"session": {"enabled": True, "reminder_window_min": 60}}
        assert due_reminder(uzt(10, 40), cfg, {}) is not None

    def test_silent_outside_killzones(self):
        assert due_reminder(uzt(7, 0), CFG, {}) is None
        assert due_reminder(uzt(16, 30), CFG, {}) is None

    def test_disabled_session_or_reminders_off(self):
        assert due_reminder(uzt(10, 2), {}, {}) is None
        assert due_reminder(uzt(10, 2), {"session": {"enabled": False}}, {}) is None
        assert (
            due_reminder(
                uzt(10, 2), {"session": {"enabled": True, "reminders": False}}, {}
            )
            is None
        )

    def test_no_reminders_on_weekends(self):
        assert due_reminder(uzt(10, 2, day=17), CFG, {}) is None  # shanba
        assert due_reminder(uzt(10, 2, day=18), CFG, {}) is None  # yakshanba


class TestTexts:
    def test_pre_session_text_covers_the_book_rules(self):
        text = pre_session_text("london_killzone").lower()
        for word in (
            "uyqu",
            "kayfiyat",
            "yangilik",
            "1%",
            "2 ta",
            "jurnal",
            "fomo",
            "korrelyatsiya",
        ):
            assert word in text, word

    def test_pre_session_text_names_the_session(self):
        assert "London" in pre_session_text("london_killzone")
        assert "NY" in pre_session_text("ny_killzone")

    def test_ai_context_lists_rules_and_state(self):
        text = ai_book_context(
            {
                "session_label": "London killzone",
                "in_killzone": True,
                "htf_trend": "bullish",
                "losses_today": 1,
                "direction": "buy",
            }
        )
        assert "London killzone" in text and "bullish" in text
        assert "RAD ETING" in text
        assert "discount" in text.lower() and "CHoCH" in text

    def test_ai_context_tolerates_missing_fields(self):
        assert "KITOB QOIDALARI" in ai_book_context({})

    def test_ai_context_has_no_markup_that_breaks_telegram_html(self):
        text = ai_book_context({"session_label": "<b>x</b>"})
        assert "<b>" not in text
