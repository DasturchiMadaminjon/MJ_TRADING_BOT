"""D4.1: «Asos» qatoridagi sessiya belgisi soat ichidagi ':' da kesilmasligi kerak.

Xato: ``note.split(':')[0]`` izohni birinchi ikki nuqtada kesardi, ya'ni
``London killzone (11:41 UZT): ...`` -> ``London killzone (11``.
"""

import unittest
from datetime import datetime, timezone

from bot import GeminiBot
from tests.test_word_plan_compliance import BotCase
from utils import sessions


class Sig:
    """Oddiy o'zgaruvchan signal."""

    reason = "SMC Setup (Q:70.0%) | Sweep (likvidlik olindi)"


class FrozenSig:
    """O'zgarmas signal (atribut yozib bo'lmaydi)."""

    __slots__ = ()
    reason = "BOS"


def note_for(symbol, hour_utc, minute, mode=None):
    """Haqiqiy session_verdict izohi (sessiya filtri yoqilgan)."""
    cfg = {"session": {"enabled": True}}
    if mode:
        cfg["session"]["mode"] = mode
    now = datetime(2026, 12, 14, hour_utc, minute, tzinfo=timezone.utc)
    return sessions.session_verdict(symbol, now, cfg)[2]


class SessionTagTests(unittest.TestCase):
    def tag(self, note):
        sig = Sig()
        GeminiBot._tag_reason(sig, {"session_note": note})
        return sig.reason

    def test_london_killzone_keeps_the_full_time(self):
        """11:41 UZT = 06:41 UTC: belgi to'liq soat bilan qo'shilishi kerak."""
        note = note_for("EUR/USD", 6, 41)
        self.assertTrue(note.startswith("London killzone (11:41 UZT)"), note)
        self.assertTrue(
            self.tag(note).endswith(" | London killzone (11:41 UZT)"), self.tag(note)
        )

    def test_asian_warning_keeps_the_time_and_the_warning_sign(self):
        note = note_for("EUR/USD", 2, 5, mode="warn")  # 07:05 UZT, Osiyo
        reason = self.tag(note)
        self.assertTrue(reason.endswith("Osiyo sessiyasi (07:05 UZT)"), reason)
        self.assertIn("⚠️", reason)

    def test_note_text_after_the_label_is_not_copied_into_reason(self):
        reason = self.tag(note_for("EUR/USD", 6, 41))
        self.assertNotIn("Katta savdo", reason)
        self.assertEqual(reason.count("|"), 2)  # asl 1 ta + yangi belgi

    def test_original_reason_is_kept_in_front(self):
        self.assertTrue(
            self.tag(note_for("EUR/USD", 6, 41)).startswith(Sig.reason + " | ")
        )

    def test_empty_or_missing_note_changes_nothing(self):
        for info in ({}, {"session_note": ""}, {"session_note": None}, None):
            sig = Sig()
            GeminiBot._tag_reason(sig, info)
            self.assertEqual(sig.reason, Sig.reason)

    def test_note_without_a_colon_is_used_whole(self):
        self.assertTrue(self.tag("Faqat belgi").endswith(" | Faqat belgi"))

    def test_immutable_signal_object_does_not_raise(self):
        GeminiBot._tag_reason(FrozenSig(), {"session_note": note_for("EUR/USD", 6, 41)})


class BookContextSessionLabelTests(BotCase):
    """AI baholash so'roviga ketadigan sessiya nomi ham to'liq bo'lishi kerak."""

    def test_ai_prompt_has_the_full_session_label(self):
        bot = self.make_bot()
        info = {"session_note": note_for("EUR/USD", 6, 41)}
        text = bot._book_context("EUR/USD", "buy", info)
        self.assertIn("London killzone (11:41 UZT)", text)

    def test_missing_note_still_builds_a_prompt(self):
        bot = self.make_bot()
        self.assertTrue(bot._book_context("EUR/USD", "buy", {}))


if __name__ == "__main__":
    unittest.main()
