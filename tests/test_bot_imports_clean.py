"""bot.py boshida eski ccxt/marshmallow tuzatmasi bo'lmasligi kerak.

Bot ccxt ni import qilmaydi (u faqat backtest_100_signals.py da); `sys.modules`
ga `ccxt.marshmallow` qo'yish keraksiz qoldiq edi.
"""

import ast
import unittest
from pathlib import Path

BOT = Path(__file__).resolve().parent.parent / "bot.py"


class BotImportsCleanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = ast.parse(BOT.read_bytes())

    def imported_names(self) -> set:
        names = set()
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        return names

    def test_bot_does_not_import_marshmallow_or_ccxt(self) -> None:
        self.assertFalse({"marshmallow", "ccxt"} & self.imported_names())

    def test_bot_does_not_patch_sys_modules_for_ccxt(self) -> None:
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                self.assertNotIn("ccxt", node.value, msg=f"qator {node.lineno}")


if __name__ == "__main__":
    unittest.main()
