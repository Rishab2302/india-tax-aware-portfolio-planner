"""End-to-end CLI smoke tests: run every script against the shipped sample assets."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests import ASSETS_DIR, SCRIPTS_DIR


def run_script(name, *args):
    return subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / name), *map(str, args)],
        capture_output=True, text=True,
    )


class TestNormalizeCLI(unittest.TestCase):
    def test_normalizes_sample_holdings_and_reports_exclusions(self):
        with tempfile.TemporaryDirectory() as td:
            proc = run_script("normalize_holdings.py",
                              "--in", ASSETS_DIR / "sample-holdings.csv",
                              "--out-dir", td)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            holdings = Path(td) / "normalized_holdings.csv"
            report = Path(td) / "normalization_report.json"
            self.assertTrue(holdings.exists())
            self.assertTrue(report.exists())
            data = json.loads(report.read_text(encoding="utf-8"))
            # The sample deliberately contains one F&O row that must be excluded.
            self.assertGreaterEqual(len(data["exclusions"]), 1)
            self.assertTrue(any("out of scope" in e["reason"].lower()
                                for e in data["exclusions"]))


class TestComputeCLI(unittest.TestCase):
    def test_engine_json_output_on_sample_gains(self):
        proc = run_script("compute_capital_gains.py",
                          "--gains", ASSETS_DIR / "sample-capital-gains.csv",
                          "--fy", "2025-26")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        # Expected from the synthetic fixture:
        # STCG 17305 (WIPRO) - 4860 (AXISBANK) = 12445; b/f STCL 7500 → 4945 @20% = 989.
        # LTCG 6768.63 (MIDCAP-DG) fully absorbed by b/f LTCL 18000 → 11231.37 remains.
        self.assertAlmostEqual(data["total_tax"], 989.0, delta=0.05)
        self.assertAlmostEqual(data["net_stcg"], 4945.0, delta=0.05)
        self.assertAlmostEqual(data["net_ltcg"], 0.0, delta=0.05)
        remaining = {(c["loss_type"], c["origin_ay"]): c["amount"]
                     for c in data["remaining_carryforward"]}
        self.assertAlmostEqual(remaining[("LTCL", "2024-25")], 11231.37, delta=0.05)


class TestCleanCLIErrors(unittest.TestCase):
    """A wrong --fy or unreadable input must produce a one-line error, not a traceback."""

    def test_unsupported_fy_is_a_clean_error(self):
        proc = run_script("compute_capital_gains.py",
                          "--gains", ASSETS_DIR / "sample-capital-gains.csv",
                          "--fy", "2019-20")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("not supported", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_simulator_rejects_bad_fy_cleanly(self):
        proc = run_script("simulate_tax_scenarios.py", "--fy", "2019-20")
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn("Traceback", proc.stderr)

    def test_normalizer_rejects_unknown_format_cleanly(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "holdings.pdf"
            bad.write_bytes(b"%PDF-1.4 not really")
            proc = run_script("normalize_holdings.py",
                              "--in", bad, "--out-dir", td)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("unsupported input format", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)


class TestSimulateCLI(unittest.TestCase):
    def test_full_pipeline_produces_review_ready_report(self):
        with tempfile.TemporaryDirectory() as td:
            norm = run_script("normalize_holdings.py",
                              "--in", ASSETS_DIR / "sample-holdings.csv",
                              "--out-dir", td)
            self.assertEqual(norm.returncode, 0, norm.stderr)
            report_path = Path(td) / "report.md"
            sim = run_script("simulate_tax_scenarios.py",
                             "--holdings", Path(td) / "normalized_holdings.csv",
                             "--gains", ASSETS_DIR / "sample-capital-gains.csv",
                             "--fy", "2025-26",
                             "--as-of", "2026-03-15",
                             "--normalization-report", Path(td) / "normalization_report.json",
                             "--out", report_path)
            self.assertEqual(sim.returncode, 0, sim.stderr)
            report = report_path.read_text(encoding="utf-8")
            self.assertIn("## 6. Review Before Execution", report)
            self.assertIn("SEBI-registered investment adviser", report)
            self.assertIn("BANKNIFTY-FUT", report)  # excluded F&O row surfaces


if __name__ == "__main__":
    unittest.main()
