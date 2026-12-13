"""utils/position_sizer.py: USD/JPY pip qiymati kursga qarab hisoblanishi kerak.

Xato: jadvalda USD/JPY uchun `pip_value_per_lot = 9.1` qattiq yozilgan (taxminan
110 kursiga mos). 1 lot = 100 000 USD, 1 pip = 0.01 JPY, ya'ni 1000 JPY. Dollarda
bu 1000 / kurs: kurs 157 da ~ $6.37. Qattiq 9.1 hajmni ~30% kichik ko'rsatardi
(risk rejadagidan ancha past ishlatilardi).
"""

import random
import unittest
from typing import Any, Dict

from utils.position_sizer import (
    INSTRUMENT_SPECS,
    calculate_position,
    pip_value_per_lot,
)

SPECS: Dict[str, Dict[str, Any]] = INSTRUMENT_SPECS


class UsdJpyPipValueTests(unittest.TestCase):
    def test_pip_value_follows_the_rate(self) -> None:
        spec = SPECS["USD/JPY"]
        self.assertAlmostEqual(pip_value_per_lot(spec, 157.0), 1000 / 157.0, places=9)
        self.assertAlmostEqual(pip_value_per_lot(spec, 125.0), 8.0, places=9)

    def test_lot_uses_the_live_pip_value(self) -> None:
        # $20 risk, 50 pip SL, kurs 157: 20 / (50 * 6.3694) = 0.0628 -> 0.06
        d = calculate_position(1000.0, 2.0, 157.0, 156.5, "USD/JPY")
        self.assertEqual(d["sl_pips"], 50.0)
        self.assertEqual(d["lot_size"], 0.06)
        self.assertFalse(d["below_min"])

    def test_old_constant_would_have_given_a_smaller_lot(self) -> None:
        d = calculate_position(1000.0, 2.0, 157.0, 156.5, "USD/JPY")
        old_lot = 20.0 / (50.0 * 9.1)  # 0.0439
        self.assertGreater(d["lot_size"], old_lot)

    def test_risk_at_min_uses_the_live_pip_value(self) -> None:
        d = calculate_position(10.0, 1.0, 157.0, 156.0, "USD/JPY")  # $0.10, 100 pip
        self.assertTrue(d["below_min"])
        self.assertAlmostEqual(d["risk_at_min"], 0.01 * 100 * 1000 / 157.0, places=6)

    def test_used_risk_never_exceeds_the_plan_and_stays_within_one_step(self) -> None:
        rnd = random.Random(5)
        for _ in range(300):
            rate = rnd.uniform(100.0, 200.0)
            dist = rnd.uniform(0.2, 3.0)
            d = calculate_position(
                rnd.uniform(500, 20000), 2.0, rate, rate - dist, "USD/JPY"
            )
            if d["lot_size"] > 0:
                pv = 1000 / rate
                used = d["lot_size"] * (dist / 0.01) * pv
                self.assertLessEqual(used, d["risk_dollar"] + 1e-6)
                self.assertGreater(
                    used, d["risk_dollar"] - 0.01 * (dist / 0.01) * pv - 1e-6
                )

    def test_other_instruments_keep_their_fixed_pip_values(self) -> None:
        self.assertEqual(pip_value_per_lot(SPECS["EUR/USD"], 1.05), 10.0)
        self.assertEqual(pip_value_per_lot(SPECS["XAU/USD"], 2400.0), 1.0)
        self.assertEqual(pip_value_per_lot(SPECS["AVAX/USD"], 5.8), 0.01)

    def test_usd_jpy_is_rate_dependent(self) -> None:
        # CHF/CAD ham kursga bog'langan: tafsilot test_position_sizer_usd_quote.py da
        self.assertTrue(SPECS["USD/JPY"].get("pip_value_quote"))


if __name__ == "__main__":
    unittest.main()
