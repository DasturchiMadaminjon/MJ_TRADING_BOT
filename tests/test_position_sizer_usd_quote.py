"""utils/position_sizer.py: USD/CHF va USD/CAD pip qiymati kursga qarab hisoblanadi.

Xato: jadvalda ikkalasi uchun ham `pip_value_per_lot = 10.0` qattiq yozilgan. Bu faqat
kotirovka valyutasi dollar bo'lgan juftliklarga (EUR/USD) to'g'ri. USD/CHF va USD/CAD da
1 lot = 100 000 USD, 1 pip = 0.0001 kotirovka valyutasi, ya'ni 10 CHF yoki 10 CAD.
Dollarda bu 10 / kurs: CHF 0.80 da $12.5, CAD 1.37 da ~$7.30.

Oqibat (qattiq 10.0 bilan):
- USD/CHF: hajm ~25% KATTA chiqardi, haqiqiy risk rejadagidan oshib ketardi;
- USD/CAD: hajm ~27% KICHIK chiqardi, risk rejadagidan ancha past ishlatilardi.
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
PAIRS = ("USD/CHF", "USD/CAD")


class PipValueFollowsTheRateTests(unittest.TestCase):
    def test_usd_chf_pip_value_follows_the_rate(self) -> None:
        spec = SPECS["USD/CHF"]
        self.assertAlmostEqual(pip_value_per_lot(spec, 0.80), 12.5, places=9)
        self.assertAlmostEqual(pip_value_per_lot(spec, 0.90), 10 / 0.90, places=9)

    def test_usd_cad_pip_value_follows_the_rate(self) -> None:
        spec = SPECS["USD/CAD"]
        self.assertAlmostEqual(pip_value_per_lot(spec, 1.25), 8.0, places=9)
        self.assertAlmostEqual(pip_value_per_lot(spec, 1.37), 10 / 1.37, places=9)

    def test_rate_dependent_instruments_are_exactly_the_usd_quote_pairs(self) -> None:
        dynamic = sorted(s for s, spec in SPECS.items() if spec.get("pip_value_quote"))
        self.assertEqual(dynamic, ["USD/CAD", "USD/CHF", "USD/JPY"])

    def test_fixed_pip_value_is_still_a_sane_reference_for_both(self) -> None:
        # entry <= 0 bo'lsa jadvaldagi qiymat olinadi: u ham real darajaga yaqin bo'lsin
        self.assertAlmostEqual(
            pip_value_per_lot(SPECS["USD/CHF"], 0.0), 12.5, delta=2.0
        )
        self.assertAlmostEqual(pip_value_per_lot(SPECS["USD/CAD"], 0.0), 7.3, delta=1.5)


class LotUsesTheLivePipValueTests(unittest.TestCase):
    def test_usd_chf_lot_does_not_exceed_the_planned_risk(self) -> None:
        # $20 risk, 50 pip SL, kurs 0.80: 20 / (50 * 12.5) = 0.032 -> 0.03
        d = calculate_position(1000.0, 2.0, 0.8000, 0.7950, "USD/CHF")
        self.assertEqual(d["sl_pips"], 50.0)
        self.assertEqual(d["lot_size"], 0.03)
        self.assertLessEqual(d["lot_size"] * 50 * 12.5, d["risk_dollar"])

    def test_usd_chf_old_constant_would_have_over_risked(self) -> None:
        d = calculate_position(1000.0, 2.0, 0.8000, 0.7950, "USD/CHF")
        old_lot = 0.04  # 20 / (50 * 10.0)
        self.assertLess(d["lot_size"], old_lot)
        self.assertGreater(old_lot * 50 * 12.5, d["risk_dollar"])  # $25 > $20

    def test_usd_cad_lot_uses_the_full_planned_risk(self) -> None:
        # $20 risk, 50 pip SL, kurs 1.37: 20 / (50 * 7.2993) = 0.0548 -> 0.05
        d = calculate_position(1000.0, 2.0, 1.3700, 1.3650, "USD/CAD")
        self.assertEqual(d["sl_pips"], 50.0)
        self.assertEqual(d["lot_size"], 0.05)

    def test_usd_cad_old_constant_would_have_under_risked(self) -> None:
        d = calculate_position(1000.0, 2.0, 1.3700, 1.3650, "USD/CAD")
        old_lot = 0.04  # 20 / (50 * 10.0)
        self.assertGreater(d["lot_size"], old_lot)

    def test_sell_side_gives_the_same_lot(self) -> None:
        buy = calculate_position(1000.0, 2.0, 0.8000, 0.7950, "USD/CHF")
        sell = calculate_position(1000.0, 2.0, 0.8000, 0.8050, "USD/CHF")
        self.assertEqual(buy["lot_size"], sell["lot_size"])

    def test_risk_at_min_uses_the_live_pip_value(self) -> None:
        d = calculate_position(10.0, 1.0, 0.80, 0.79, "USD/CHF")  # $0.10, 100 pip
        self.assertTrue(d["below_min"])
        self.assertAlmostEqual(d["risk_at_min"], 0.01 * 100 * 10 / 0.80, places=6)

    def test_used_risk_never_exceeds_the_plan_and_stays_within_one_step(self) -> None:
        rnd = random.Random(11)
        for symbol, low, high, pip in (
            ("USD/CHF", 0.70, 1.00, 0.0001),
            ("USD/CAD", 1.20, 1.50, 0.0001),
        ):
            for _ in range(300):
                rate = rnd.uniform(low, high)
                dist = rnd.uniform(10, 100) * pip
                d = calculate_position(
                    rnd.uniform(500, 20000), 2.0, rate, rate - dist, symbol
                )
                if d["lot_size"] > 0:
                    pv = 10 / rate
                    used = d["lot_size"] * (dist / pip) * pv
                    step_risk = 0.01 * (dist / pip) * pv
                    self.assertLessEqual(used, d["risk_dollar"] + 1e-6)
                    self.assertGreater(used, d["risk_dollar"] - step_risk - 1e-6)

    def test_other_instruments_keep_their_fixed_pip_values(self) -> None:
        self.assertEqual(pip_value_per_lot(SPECS["EUR/USD"], 1.05), 10.0)
        self.assertEqual(pip_value_per_lot(SPECS["GBP/USD"], 1.27), 10.0)
        self.assertEqual(pip_value_per_lot(SPECS["XAU/USD"], 2400.0), 1.0)


if __name__ == "__main__":
    unittest.main()
