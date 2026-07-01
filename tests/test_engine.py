"""Tests for compute_capital_gains.py — FY-versioned rates, classification, set-off, carryforward."""
import unittest
from datetime import date

from tests import SCRIPTS_DIR  # noqa: F401  (ensures sys.path shim runs)

import compute_capital_gains as ccg


FY = "2025-26"


def sale(**kw):
    base = dict(
        instrument_id="X", asset_type="equity", units=1.0,
        purchase_date=date(2024, 1, 10), sale_date=date(2025, 9, 10),
        cost_per_unit=100.0, sale_price_per_unit=150.0,
        transfer_expenses=0.0, stt=0.0, exit_load=0.0,
    )
    base.update(kw)
    return ccg.SaleRecord(**base)


class TestFYRules(unittest.TestCase):
    def test_fy_2025_26_rates(self):
        rules = ccg.get_fy_rules(FY)
        self.assertEqual(rules["stcg_111a_rate"], 0.20)
        self.assertEqual(rules["ltcg_112a_rate"], 0.125)
        self.assertEqual(rules["ltcg_112a_exemption"], 125000.0)
        self.assertEqual(rules["carryforward_assessment_years"], 8)

    def test_unsupported_fy_raises(self):
        with self.assertRaises(ccg.UnsupportedFinancialYearError):
            ccg.get_fy_rules("2019-20")

    def test_fy_to_ay(self):
        self.assertEqual(ccg.fy_to_ay("2025-26"), "2026-27")


class TestHoldingClassification(unittest.TestCase):
    def test_exactly_twelve_months_is_short_term(self):
        # Statute requires holding MORE than 12 months for long-term.
        self.assertEqual(
            ccg.classify_holding_term(date(2024, 6, 10), date(2025, 6, 10)), "short")

    def test_twelve_months_plus_one_day_is_long_term(self):
        self.assertEqual(
            ccg.classify_holding_term(date(2024, 6, 10), date(2025, 6, 11)), "long")

    def test_month_end_clamping_leap_year(self):
        # 2024-02-29 + 12 months clamps to 2025-02-28.
        self.assertEqual(ccg.add_months(date(2024, 2, 29), 12), date(2025, 2, 28))
        self.assertEqual(
            ccg.classify_holding_term(date(2024, 2, 29), date(2025, 2, 28)), "short")
        self.assertEqual(
            ccg.classify_holding_term(date(2024, 2, 29), date(2025, 3, 1)), "long")


class TestGainComputation(unittest.TestCase):
    def test_transfer_expenses_reduce_gain_but_stt_does_not(self):
        rec = sale(units=10.0, transfer_expenses=50.0, stt=20.0)
        gain = ccg.compute_sale_gain(rec, FY)
        # (150-100)*10 - 50 = 450; STT tracked separately, never deducted.
        self.assertAlmostEqual(gain.gain, 450.0, places=2)
        self.assertEqual(gain.term, "long")
        self.assertAlmostEqual(gain.stt, 20.0, places=2)

    def test_sale_outside_fy_raises(self):
        rec = sale(sale_date=date(2024, 5, 1))
        with self.assertRaises(ValueError):
            ccg.compute_sale_gain(rec, FY)


class TestSetOffAndTax(unittest.TestCase):
    def _assess(self, sales, cf=()):
        return ccg.run_assessment(list(sales), list(cf), FY)

    def test_stcl_offsets_stcg_then_ltcg(self):
        sales = [
            # STCG 100000
            sale(units=100, purchase_date=date(2025, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=100, sale_price_per_unit=1100),
            # STCL 30000
            sale(units=30, purchase_date=date(2025, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=2000, sale_price_per_unit=1000),
            # LTCG 200000
            sale(units=100, purchase_date=date(2023, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=100, sale_price_per_unit=2100),
            # LTCL 50000
            sale(units=50, purchase_date=date(2023, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=2000, sale_price_per_unit=1000),
        ]
        r = self._assess(sales)
        self.assertAlmostEqual(r.net_stcg, 70000.0, places=2)
        self.assertAlmostEqual(r.net_ltcg, 150000.0, places=2)
        self.assertAlmostEqual(r.taxable_ltcg, 25000.0, places=2)   # 150000 - 125000
        self.assertAlmostEqual(r.stcg_tax, 14000.0, places=2)       # 70000 * 20%
        self.assertAlmostEqual(r.ltcg_tax, 3125.0, places=2)        # 25000 * 12.5%
        self.assertAlmostEqual(r.total_tax, 17125.0, places=2)

    def test_excess_stcl_flows_to_ltcg(self):
        sales = [
            sale(units=40, purchase_date=date(2025, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=100, sale_price_per_unit=1100),   # STCG 40000
            sale(units=100, purchase_date=date(2025, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=2000, sale_price_per_unit=1000),  # STCL 100000
            sale(units=90, purchase_date=date(2023, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=100, sale_price_per_unit=1100),   # LTCG 90000
        ]
        r = self._assess(sales)
        self.assertAlmostEqual(r.net_stcg, 0.0, places=2)
        self.assertAlmostEqual(r.net_ltcg, 30000.0, places=2)  # 90000 - 60000 excess STCL
        self.assertAlmostEqual(r.total_tax, 0.0, places=2)     # under 112A exemption

    def test_ltcl_never_offsets_stcg(self):
        sales = [
            sale(units=100, purchase_date=date(2025, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=100, sale_price_per_unit=1100),   # STCG 100000
            sale(units=50, purchase_date=date(2023, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=2000, sale_price_per_unit=1000),  # LTCL 50000
        ]
        r = self._assess(sales)
        self.assertAlmostEqual(r.net_stcg, 100000.0, places=2)
        self.assertAlmostEqual(r.stcg_tax, 20000.0, places=2)
        # Unused LTCL becomes a fresh carryforward tagged with the current AY.
        cf_types = {(c.loss_type, c.origin_ay) for c in r.remaining_carryforward}
        self.assertIn(("LTCL", "2026-27"), cf_types)

    def test_brought_forward_applied_after_current_year_fifo(self):
        sales = [
            sale(units=100, purchase_date=date(2023, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=100, sale_price_per_unit=1100),   # LTCG 100000
        ]
        cf = [
            ccg.CarriedForwardLoss(origin_ay="2024-25", loss_type="LTCL", amount=50000.0),
            ccg.CarriedForwardLoss(origin_ay="2023-24", loss_type="LTCL", amount=30000.0),
        ]
        r = self._assess(sales, cf)
        self.assertAlmostEqual(r.net_ltcg, 20000.0, places=2)
        # Oldest loss must be consumed first.
        applied = [e for e in r.setoff_ledger if e.get("source_origin_ay")]
        self.assertEqual(applied[0]["source_origin_ay"], "2023-24")

    def test_expired_carryforward_not_applied(self):
        sales = [
            sale(units=100, purchase_date=date(2023, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=100, sale_price_per_unit=1100),   # LTCG 100000
        ]
        cf = [ccg.CarriedForwardLoss(origin_ay="2017-18", loss_type="LTCL", amount=40000.0)]
        r = self._assess(sales, cf)
        self.assertAlmostEqual(r.net_ltcg, 100000.0, places=2)
        self.assertTrue(any(c.origin_ay == "2017-18" for c in r.expired_carryforward))
        self.assertTrue(any("expire" in w.lower() for w in r.warnings))

    def test_carryforward_usability_window_is_eight_ays(self):
        rules = ccg.get_fy_rules(FY)
        # Loss of AY 2018-19 is usable through AY 2026-27 (8 following AYs).
        self.assertTrue(ccg.is_carryforward_usable("2018-19", "2026-27", rules))
        self.assertFalse(ccg.is_carryforward_usable("2017-18", "2026-27", rules))

    def test_exemption_boundary(self):
        sales = [
            sale(units=125, purchase_date=date(2023, 5, 1), sale_date=date(2025, 12, 1),
                 cost_per_unit=0.0, sale_price_per_unit=1000.0),  # LTCG 125000 exactly
        ]
        r = self._assess(sales)
        self.assertAlmostEqual(r.total_tax, 0.0, places=2)


class TestCarryforwardInputValidation(unittest.TestCase):
    """A brought-forward loss must originate in an AY strictly before the current one."""

    def _assess_with_cf(self, origin_ay):
        sales = [sale(units=100, purchase_date=date(2023, 5, 1),
                      sale_date=date(2025, 12, 1),
                      cost_per_unit=100, sale_price_per_unit=1100)]
        cf = [ccg.CarriedForwardLoss(origin_ay=origin_ay, loss_type="LTCL",
                                     amount=1000.0)]
        return ccg.run_assessment(sales, cf, FY)

    def test_future_origin_ay_is_rejected(self):
        with self.assertRaises(ValueError):
            self._assess_with_cf("2027-28")

    def test_current_ay_origin_is_rejected(self):
        # A loss of the current AY is a current-year loss, not a carryforward.
        with self.assertRaises(ValueError):
            self._assess_with_cf("2026-27")

    def test_malformed_origin_ay_is_rejected(self):
        with self.assertRaises(ValueError):
            self._assess_with_cf("FY24")


if __name__ == "__main__":
    unittest.main()
