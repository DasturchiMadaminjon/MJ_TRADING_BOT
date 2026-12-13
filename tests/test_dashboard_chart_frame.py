"""templates/index.html: grafik ramkasi rasmni kesmasligi kerak.

Xato: ramka `aspect-ratio` + `max-height` bilan cheklangan, rasm esa grid ichida
`height: 100%` bilan tabiiy balandligiga cho'zilib, `overflow: hidden` uni pastdan
kesardi. Rasm ramkaga mutlaq (absolute) mahkamlanishi kerak.
"""

import re
import unittest
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "index.html"


class ChartFrameTests(unittest.TestCase):
    def rule(self, selector: str) -> str:
        html = TEMPLATE.read_text(encoding="utf-8")
        match = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", html)
        if match is None:
            self.fail(f"CSS qoidasi topilmadi: {selector}")
        return match.group(1)

    def test_image_is_pinned_to_the_frame_and_fully_contained(self) -> None:
        rule = self.rule(".chart-frame img")
        self.assertRegex(rule, r"position:\s*absolute")
        self.assertRegex(rule, r"inset:\s*0")
        self.assertRegex(rule, r"width:\s*100%")
        self.assertRegex(rule, r"height:\s*100%")
        self.assertRegex(rule, r"object-fit:\s*contain")

    def test_frame_is_a_bounded_positioning_context(self) -> None:
        rule = self.rule(".chart-frame")
        self.assertRegex(rule, r"position:\s*relative")
        self.assertRegex(rule, r"max-height:")
        self.assertRegex(rule, r"overflow:\s*hidden")


if __name__ == "__main__":
    unittest.main()
