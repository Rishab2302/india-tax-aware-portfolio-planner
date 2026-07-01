"""Tests for normalize_holdings.py — header mapping, lot recovery, out-of-scope detection."""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from tests import SCRIPTS_DIR  # noqa: F401

import normalize_holdings as nh


def raw_row(**kw):
    base = {
        "Symbol": "TCS", "ISIN": "INE467B01029", "Name": "Tata Consultancy Services Ltd",
        "Category": "Equity", "Qty": "25", "Purchase Dt": "2025-06-05",
        "Buy Price": "4120.00", "LTP": "3495.00",
    }
    base.update(kw)
    return base


class TestHeaderMapping(unittest.TestCase):
    def test_broker_style_headers_are_mapped(self):
        result = nh.normalize_rows([raw_row()])
        self.assertEqual(len(result.lots), 1)
        lot = result.lots[0]
        self.assertEqual(lot.instrument_id, "TCS")
        self.assertEqual(lot.asset_type, "equity")
        self.assertAlmostEqual(lot.units, 25.0)
        self.assertEqual(lot.purchase_date, date(2025, 6, 5))
        self.assertAlmostEqual(lot.cost_per_unit, 4120.0)
        self.assertAlmostEqual(lot.current_price_per_unit, 3495.0)
        self.assertEqual(lot.cost_basis_quality, "lot")

    def test_ddmmyyyy_dates_parse(self):
        result = nh.normalize_rows([raw_row(**{"Purchase Dt": "05-06-2025"})])
        self.assertEqual(result.lots[0].purchase_date, date(2025, 6, 5))

    def test_equity_mf_and_etf_classification(self):
        mf = nh.normalize_rows([raw_row(Category="Equity Mutual Fund")]).lots[0]
        etf = nh.normalize_rows([raw_row(Category="Equity ETF")]).lots[0]
        self.assertEqual(mf.asset_type, "equity_mf")
        self.assertEqual(etf.asset_type, "equity")


class TestLotRecovery(unittest.TestCase):
    def test_multiple_lots_preserved_not_averaged(self):
        rows = [
            raw_row(**{"Purchase Dt": "2024-01-05", "Buy Price": "3200"}),
            raw_row(**{"Purchase Dt": "2025-06-05", "Buy Price": "4120"}),
        ]
        result = nh.normalize_rows(rows)
        self.assertEqual(len(result.lots), 2)
        self.assertEqual({l.cost_basis_quality for l in result.lots}, {"lot"})

    def test_average_cost_input_is_flagged_not_silently_accepted(self):
        row = raw_row()
        del row["Buy Price"]
        row["Avg Cost"] = "3900.00"
        result = nh.normalize_rows([row])
        self.assertEqual(result.lots[0].cost_basis_quality, "average_cost_assumed")
        self.assertTrue(any("average" in w.lower() for w in result.warnings))

    def test_missing_purchase_date_kept_with_warning(self):
        row = raw_row(**{"Purchase Dt": ""})
        result = nh.normalize_rows([row])
        self.assertEqual(len(result.lots), 1)
        self.assertIsNone(result.lots[0].purchase_date)
        self.assertTrue(any("purchase date" in w.lower() for w in result.warnings))

    def test_fifo_rebuild_from_transactions(self):
        txns = [
            {"date": "2024-01-05", "instrument_id": "INFY", "action": "buy",
             "units": "10", "price_per_unit": "100", "charges": "0"},
            {"date": "2024-06-10", "instrument_id": "INFY", "action": "buy",
             "units": "10", "price_per_unit": "120", "charges": "0"},
            {"date": "2025-01-20", "instrument_id": "INFY", "action": "sell",
             "units": "15", "price_per_unit": "150", "charges": "0"},
        ]
        open_lots, realized = nh.rebuild_lots_from_transactions(txns)
        self.assertEqual(len(open_lots), 1)
        self.assertAlmostEqual(open_lots[0].units, 5.0)
        self.assertAlmostEqual(open_lots[0].cost_per_unit, 120.0)
        self.assertEqual(open_lots[0].purchase_date, date(2024, 6, 10))
        self.assertEqual(len(realized), 2)  # 10 @ 100 and 5 @ 120


class TestOutOfScopeDetection(unittest.TestCase):
    def test_unsupported_assets_are_excluded_politely(self):
        cases = {
            "BANKNIFTY-FUT": "F&O",
            "BTC-HOLDING": "Crypto",
            "PARENTCO-RSU": "RSU",
            "AAPL": "US Stock",
            "GILT-DG": "Debt Fund",
        }
        rows = [raw_row(Symbol=sym, Category=cat) for sym, cat in cases.items()]
        result = nh.normalize_rows(rows)
        self.assertEqual(len(result.lots), 0)
        self.assertEqual(len(result.exclusions), len(cases))
        for exc in result.exclusions:
            self.assertIn("out of scope", exc["reason"].lower())


class TestFileInputs(unittest.TestCase):
    def test_json_input(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "holdings.json"
            p.write_text(json.dumps([raw_row()]), encoding="utf-8")
            result = nh.normalize_file(p)
            self.assertEqual(len(result.lots), 1)

    def test_excel_input(self):
        try:
            import openpyxl
        except ImportError:
            self.skipTest("openpyxl not installed")
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "holdings.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            row = raw_row()
            ws.append(list(row.keys()))
            ws.append(list(row.values()))
            wb.save(p)
            result = nh.normalize_file(p)
            self.assertEqual(len(result.lots), 1)
            self.assertEqual(result.lots[0].instrument_id, "TCS")


if __name__ == "__main__":
    unittest.main()
