"""utils/position_sizer.py: kripto hajmi COIN hisobida bo'lishi kerak.

Modul qoidasi: "Crypto: 1 birlik = 1 coin". SOL/XRP/AVAX jadvalida
`pip_value_per_lot` `pip_size` ga mos emasdi, shuning uchun AVAX signalida
"Hajm: 0.7 AVAX" chiqardi (haqiqiy hajm ~71.9 AVAX, MT5 lot 7.19 shunga mos).
"""

import random
import unittest
from typing import Any, Dict

from utils.position_sizer import (
    INSTRUMENT_SPECS,
    calculate_position,
    format_position_line,
)

SPECS: Dict[str, Dict[str, Any]] = INSTRUMENT_SPECS
CRYPTO = [s for s, spec in SPECS.items() if spec.get("is_crypto")]


class CryptoSizesAreInCoinsTests(unittest.TestCase):
    def test_every_crypto_spec_risks_one_pip_move_per_coin(self) -> None:
        for sym in CRYPTO:
            spec = SPECS[sym]
            self.assertAlmostEqual(
                float(spec["pip_value_per_lot"]),
                float(spec["pip_size"]),
                places=12,
                msg=sym,
            )

    def test_avax_dashboard_signal_is_sized_in_coins(self) -> None:
        d = calculate_position(659.95, 2.0, 5.866, 5.6826, "AVAX/USD")
        self.assertEqual(d["risk_dollar"], 13.2)
        self.assertEqual(d["lot_size"], 71.9)
        self.assertEqual(d["unit"], "AVAX")
        self.assertFalse(d["below_min"])

    def test_telegram_line_shows_coins_not_hundredths(self) -> None:
        line = format_position_line(
            659.95, 2.0, 5.866, 5.6826, 6.1411, 6.4162, "AVAX/USD"
        )
        self.assertIn("71.9 AVAX", line)
        self.assertNotIn(">0.7 AVAX", line)

    def test_sol_and_xrp_use_the_same_coin_units(self) -> None:
        sol = calculate_position(1000.0, 2.0, 150.0, 147.0, "SOL/USDT")
        self.assertEqual(sol["lot_size"], 6.6)  # $20 / $3
        xrp = calculate_position(1000.0, 2.0, 2.0, 1.95, "XRP/USDT")
        self.assertEqual(xrp["lot_size"], 400.0)  # $20 / $0.05

    def test_used_risk_is_within_one_step_of_the_plan(self) -> None:
        rnd = random.Random(11)
        for _ in range(300):
            sym = rnd.choice(CRYPTO)
            spec = SPECS[sym]
            entry = rnd.uniform(0.3, 300)
            dist = entry * rnd.uniform(0.005, 0.08)
            sl = entry - dist
            d = calculate_position(rnd.uniform(500, 20000), 2.0, entry, sl, sym)
            step = float(spec.get("step", spec["min_lot"]))
            if d["lot_size"] > 0:
                used = d["lot_size"] * abs(entry - sl)
                self.assertLessEqual(used, d["risk_dollar"] + 1e-6, sym)
                self.assertGreaterEqual(
                    used, d["risk_dollar"] - step * abs(entry - sl) - 1e-6, sym
                )

    def test_below_min_reports_a_realistic_risk_at_the_minimum(self) -> None:
        d = calculate_position(1.0, 1.0, 5.0, 4.5, "AVAX/USD")  # $0.01 / $0.5 = 0.02
        self.assertTrue(d["below_min"])
        self.assertAlmostEqual(d["risk_at_min"], 0.05, places=6)  # 0.1 coin x $0.5


if __name__ == "__main__":
    unittest.main()
