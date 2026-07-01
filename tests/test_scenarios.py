"""Tests for simulate_tax_scenarios.py — the eight required cases from the testing plan."""
import unittest
from datetime import date

from tests import SCRIPTS_DIR  # noqa: F401

import compute_capital_gains as ccg
import normalize_holdings as nh
import simulate_tax_scenarios as sts


FY = "2025-26"
AS_OF = date(2026, 3, 15)


def lot(**kw):
    base = dict(
        lot_id="L1", instrument_id="TCS", isin="", name="Tata Consultancy Services Ltd",
        asset_type="equity", units=25.0, purchase_date=date(2025, 6, 5),
        cost_per_unit=4120.0, current_price_per_unit=3495.0,
        exit_load_pct=None, exit_load_min_days=None,
        cost_basis_quality="lot", source="test",
    )
    base.update(kw)
    return nh.Lot(**base)


def stcg_sale(amount=50000.0):
    """A realized short-term gain of `amount` inside FY 2025-26."""
    return ccg.SaleRecord(
        instrument_id="WIPRO", asset_type="equity", units=1.0,
        purchase_date=date(2025, 4, 10), sale_date=date(2025, 8, 20),
        cost_per_unit=0.0, sale_price_per_unit=amount,
        transfer_expenses=0.0, stt=0.0, exit_load=0.0,
    )


def ltcg_sale(amount=250000.0):
    return ccg.SaleRecord(
        instrument_id="MIDCAP-DG", asset_type="equity_mf", units=1.0,
        purchase_date=date(2023, 4, 10), sale_date=date(2025, 8, 20),
        cost_per_unit=0.0, sale_price_per_unit=amount,
        transfer_expenses=0.0, stt=0.0, exit_load=0.0,
    )


def by_name(sim, name):
    matches = [s for s in sim.scenarios if s.name == name]
    return matches[0] if matches else None


class TestCase1HarvestLossesAgainstRealizedSTCG(unittest.TestCase):
    def test_harvest_scenario_offsets_realized_stcg(self):
        sim = sts.run_simulation(
            lots=[lot()], sales=[stcg_sale(50000.0)], carried_forward=[],
            fy=FY, as_of=AS_OF)
        harvest = by_name(sim, "harvest_losses")
        self.assertIsNotNone(harvest)
        # Unrealized ST loss on TCS = (3495-4120)*25 = -15625 → saves ~20% of it.
        self.assertGreater(harvest.est_tax_saved, 3000.0)
        self.assertGreater(harvest.net_benefit, 0.0)
        self.assertIn("TCS", str(harvest.details))
        self.assertEqual(sim.scenarios[0].name, "harvest_losses")


class TestCase2BookLTCGWithinThreshold(unittest.TestCase):
    def test_booking_stays_within_112a_headroom(self):
        lots = [
            lot(lot_id="L1", instrument_id="RELIANCE", units=40.0,
                purchase_date=date(2023, 11, 14), cost_per_unit=1000.0,
                current_price_per_unit=3000.0),  # LT gain 80000
            lot(lot_id="L2", instrument_id="HDFCBANK", units=40.0,
                purchase_date=date(2023, 2, 1), cost_per_unit=500.0,
                current_price_per_unit=2000.0),  # LT gain 60000
        ]
        sim = sts.run_simulation(lots=lots, sales=[], carried_forward=[],
                                 fy=FY, as_of=AS_OF)
        book = by_name(sim, "book_ltcg_112a")
        self.assertIsNotNone(book)
        self.assertGreater(book.details["gains_booked"], 0.0)
        self.assertLessEqual(book.details["gains_booked"], 125000.0)
        # Booking within the threshold must not create current-year tax.
        self.assertAlmostEqual(book.details["additional_tax_now"], 0.0, places=2)


class TestCase3CarriedForwardLosses(unittest.TestCase):
    def test_brought_forward_ltcl_absorbed_and_quantified(self):
        cf = [ccg.CarriedForwardLoss(origin_ay="2024-25", loss_type="LTCL", amount=40000.0)]
        sim = sts.run_simulation(lots=[], sales=[ltcg_sale(250000.0)],
                                 carried_forward=cf, fy=FY, as_of=AS_OF)
        cf_scn = by_name(sim, "use_carried_forward_losses")
        self.assertIsNotNone(cf_scn)
        self.assertAlmostEqual(cf_scn.details["loss_absorbed"], 40000.0, places=2)
        # (250000-125000)*12.5% = 15625 without cf; (210000-125000)*12.5% = 10625 with.
        self.assertAlmostEqual(cf_scn.est_tax_saved, 5000.0, places=2)
        self.assertAlmostEqual(cf_scn.details["remaining_carryforward"], 0.0, places=2)


class TestCase4ExitLoadWipesBenefit(unittest.TestCase):
    def test_do_nothing_wins_when_exit_load_exceeds_tax_saved(self):
        mf = lot(lot_id="L1", instrument_id="QSMALL-DG", asset_type="equity_mf",
                 units=1000.0, purchase_date=date(2025, 10, 1),
                 cost_per_unit=405.0, current_price_per_unit=400.0,
                 exit_load_pct=0.01, exit_load_min_days=365)
        sim = sts.run_simulation(lots=[mf], sales=[stcg_sale(50000.0)],
                                 carried_forward=[], fy=FY, as_of=AS_OF)
        harvest = by_name(sim, "harvest_losses")
        self.assertIsNotNone(harvest)
        # Tax saved = 5000 loss * 20% = 1000; exit load alone = 1% of ~400000 = 4000.
        self.assertLess(harvest.net_benefit, 0.0)
        self.assertTrue(any("exit load" in w.lower() for w in harvest.warnings))
        self.assertEqual(sim.scenarios[0].name, "do_nothing")


class TestCase5IncompleteCostBasis(unittest.TestCase):
    def test_degrades_confidence_instead_of_crashing_or_overstating(self):
        broken = lot(lot_id="L1", instrument_id="MYSTERY", cost_per_unit=None,
                     cost_basis_quality="incomplete")
        sim = sts.run_simulation(lots=[broken], sales=[stcg_sale(50000.0)],
                                 carried_forward=[], fy=FY, as_of=AS_OF)
        self.assertNotEqual(sim.confidence, "high")
        self.assertTrue(any("cost" in w.lower() for w in sim.warnings))
        harvest = by_name(sim, "harvest_losses")
        if harvest is not None:
            # A lot with unknown cost must contribute zero claimed savings.
            self.assertAlmostEqual(harvest.est_tax_saved, 0.0, places=2)


class TestCase6SalaryOnlyNoGains(unittest.TestCase):
    def test_runs_cleanly_with_no_capital_activity(self):
        sim = sts.run_simulation(lots=[], sales=[], carried_forward=[], fy=FY,
                                 as_of=AS_OF,
                                 profile={"salary_income": 1500000.0, "regime": "new"})
        self.assertAlmostEqual(sim.baseline.total_tax, 0.0, places=2)
        self.assertEqual(sim.scenarios[0].name, "do_nothing")
        report = sts.build_report(sim)
        self.assertIn("Review Before Execution", report)


class TestCase7RegimeQuestion(unittest.TestCase):
    def test_old_regime_input_produces_regime_note_for_ca(self):
        sim = sts.run_simulation(lots=[lot()], sales=[stcg_sale(50000.0)],
                                 carried_forward=[], fy=FY, as_of=AS_OF,
                                 profile={"regime": "old", "deductions": 150000.0})
        report = sts.build_report(sim)
        self.assertIn("regime", report.lower())
        # 111A/112A special rates are the same under both regimes; the report
        # must say so and route the regime comparison to a CA.
        self.assertIn("both", report.lower())
        self.assertIn("Chartered Accountant", report)


class TestCase8UnsupportedAssets(unittest.TestCase):
    def test_out_of_scope_exclusions_surface_in_report(self):
        exclusions = [{
            "instrument": "BANKNIFTY-FUT",
            "reason": "Futures & Options (F&O) holdings are out of scope for this "
                      "MVP and were not analysed.",
        }]
        sim = sts.run_simulation(lots=[lot()], sales=[], carried_forward=[],
                                 fy=FY, as_of=AS_OF, exclusions=exclusions)
        report = sts.build_report(sim)
        self.assertIn("BANKNIFTY-FUT", report)
        self.assertIn("out of scope", report.lower())


class TestHarvestSkipsLotsPurchasedOnOrAfterAsOf(unittest.TestCase):
    def test_late_purchase_does_not_crash_simulation(self):
        late = lot(lot_id="L1", instrument_id="LATEBUY",
                   purchase_date=date(2026, 3, 20),  # after AS_OF
                   cost_per_unit=100.0, current_price_per_unit=80.0)
        sim = sts.run_simulation(lots=[late], sales=[stcg_sale(50000.0)],
                                 carried_forward=[], fy=FY, as_of=AS_OF)
        harvest = by_name(sim, "harvest_losses")
        if harvest is not None:
            self.assertNotIn("LATEBUY", harvest.details.get("lots", []))
        joined = " ".join(sim.warnings).lower()
        self.assertIn("latebuy", joined)


class TestBookLtcgCappedByExemptionHeadroom(unittest.TestCase):
    def test_losses_do_not_expand_the_booking_cap_or_inflate_savings(self):
        lots = [
            lot(lot_id="L1", instrument_id="BIGWIN", units=100.0,
                purchase_date=date(2023, 5, 1), cost_per_unit=0.0,
                current_price_per_unit=1000.0),   # LT gain 100000
            lot(lot_id="L2", instrument_id="ALSOWIN", units=90.0,
                purchase_date=date(2023, 5, 1), cost_per_unit=0.0,
                current_price_per_unit=1000.0),   # LT gain 90000
        ]
        cf = [ccg.CarriedForwardLoss(origin_ay="2024-25", loss_type="LTCL",
                                     amount=50000.0)]
        sim = sts.run_simulation(lots=lots, sales=[], carried_forward=cf,
                                 fy=FY, as_of=AS_OF)
        book = by_name(sim, "book_ltcg_112a")
        self.assertIsNotNone(book)
        # Booked gains never exceed the 112A exemption headroom, even though
        # the b/f loss would keep marginal tax at zero far beyond it.
        self.assertLessEqual(book.details["gains_booked"], 125000.0)
        # 100000 booked - 50000 absorbed by the b/f LTCL -> only the
        # exemption-funded 50000 counts as new saving (50000 * 12.5%).
        self.assertAlmostEqual(book.details["gains_booked"], 100000.0, places=2)
        self.assertAlmostEqual(book.est_tax_saved, 6250.0, places=2)
        self.assertTrue(any("loss" in w.lower() for w in book.warnings))


class TestInvalidCarryforwardDegradesNotCrashes(unittest.TestCase):
    def test_simulator_warns_and_skips_invalid_origin_ay(self):
        cf = [
            ccg.CarriedForwardLoss(origin_ay="2027-28", loss_type="LTCL",
                                   amount=40000.0),  # future AY: invalid
            ccg.CarriedForwardLoss(origin_ay="2024-25", loss_type="LTCL",
                                   amount=10000.0),  # valid
        ]
        sim = sts.run_simulation(lots=[], sales=[ltcg_sale(250000.0)],
                                 carried_forward=cf, fy=FY, as_of=AS_OF)
        # The invalid record is skipped with a warning; the valid one applies.
        self.assertTrue(any("2027-28" in w for w in sim.warnings))
        self.assertAlmostEqual(sim.baseline.net_ltcg, 240000.0, places=2)


class TestReportContract(unittest.TestCase):
    def _report(self):
        sim = sts.run_simulation(lots=[lot()], sales=[stcg_sale(50000.0)],
                                 carried_forward=[], fy=FY, as_of=AS_OF)
        return sts.build_report(sim), sim

    def test_required_sections_present(self):
        report, _ = self._report()
        for section in ["# India Tax-Aware Portfolio Scenario Report",
                        "## 1. Assumptions",
                        "## 2. Input Summary (Redacted)",
                        "## 3. Scenario Comparison",
                        "## 4. Scenario Details",
                        "## 5. Missing Data & Warnings",
                        "## 6. Review Before Execution"]:
            self.assertIn(section, report, section)
        self.assertIn("SEBI-registered investment adviser", report)
        self.assertIn("Chartered Accountant", report)

    def test_scenario_language_not_imperative(self):
        report, sim = self._report()
        self.assertIn("candidate", report.lower())
        for scn in sim.scenarios:
            for action in scn.candidate_actions:
                self.assertFalse(action.startswith(("Buy ", "Sell ")),
                                 f"imperative candidate action: {action!r}")

    def test_as_of_outside_fy_is_clamped_with_warning(self):
        sim = sts.run_simulation(lots=[lot()], sales=[], carried_forward=[],
                                 fy=FY, as_of=date(2026, 7, 1))
        self.assertTrue(any("outside" in w.lower() for w in sim.warnings))


if __name__ == "__main__":
    unittest.main()
