"""Telegram matnlaridagi misol raqamlar soxta bo'lishi kerak (repo ochiq bo'lsa).

Xato xabarida raqamning o'zi ko'rsatilmaydi, faqat qator raqami.
"""

import re
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent / "utils" / "telegram.py"
FAKE_NUMBERS = frozenset({"12345678", "123456789", "998901234567"})
LONG_NUMBER = re.compile(r"\d{7,13}")


class ExampleNumbersAreFakeTests(unittest.TestCase):
    def test_long_numbers_inside_code_examples_are_fake(self) -> None:
        text = SOURCE.read_bytes().decode("utf-8")
        suspicious = []
        for lineno, line in enumerate(text.splitlines(), 1):
            if "<code>" not in line:
                continue
            if any(n not in FAKE_NUMBERS for n in LONG_NUMBER.findall(line)):
                suspicious.append(lineno)
        self.assertEqual(
            suspicious,
            [],
            msg="<code> misolida haqiqiy hisobga o'xshash raqam bor (qator raqami)",
        )


if __name__ == "__main__":
    unittest.main()
