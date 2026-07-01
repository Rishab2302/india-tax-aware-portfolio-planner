"""Tests for redact_sensitive_fields.py — PAN/Aadhaar/TAN/IFSC/account/contact redaction."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests import SCRIPTS_DIR

import redact_sensitive_fields as rsf


class TestPatternRedaction(unittest.TestCase):
    def test_pan_is_redacted(self):
        out = rsf.redact_text("PAN: ABCPE1234F filed for AY 2026-27")
        self.assertNotIn("ABCPE1234F", out)
        self.assertIn("[PAN-REDACTED]", out)

    def test_tan_is_redacted(self):
        out = rsf.redact_text("Deductor TAN MUMB12345C on Form 16")
        self.assertNotIn("MUMB12345C", out)
        self.assertIn("[TAN-REDACTED]", out)

    def test_aadhaar_plain_and_spaced(self):
        for aadhaar in ("234567890123", "2345 6789 0123", "2345-6789-0123"):
            out = rsf.redact_text(f"Aadhaar {aadhaar} linked")
            self.assertNotIn(aadhaar, out, aadhaar)
            self.assertIn("[AADHAAR-REDACTED]", out)

    def test_ifsc_is_redacted(self):
        out = rsf.redact_text("IFSC HDFC0001234, savings account")
        self.assertNotIn("HDFC0001234", out)
        self.assertIn("[IFSC-REDACTED]", out)

    def test_long_account_number_is_redacted(self):
        out = rsf.redact_text("credited to account 50100234567891 on 12-Jan")
        self.assertNotIn("50100234567891", out)
        self.assertIn("[ACCOUNT-REDACTED]", out)

    def test_email_and_phone_are_redacted(self):
        out = rsf.redact_text("Contact taxpayer.name@example.com or 9876543210")
        self.assertNotIn("taxpayer.name@example.com", out)
        self.assertNotIn("9876543210", out)

    def test_monetary_decimal_amounts_survive(self):
        # Amounts with a decimal part must NOT be treated as account numbers.
        out = rsf.redact_text("Total consideration 1234567890.50 INR")
        self.assertIn("1234567890.50", out)

    def test_small_numbers_survive(self):
        out = rsf.redact_text("Bought 150 units at 2310.50 in 2024")
        self.assertIn("150", out)
        self.assertIn("2310.50", out)

    def test_keyword_line_values_are_redacted(self):
        text = "Employer Name: Synthetic Widgets Pvt Ltd\nUnits: 40"
        out = rsf.redact_text(text)
        self.assertNotIn("Synthetic Widgets", out)
        self.assertIn("Units: 40", out)

    def test_address_line_is_redacted(self):
        out = rsf.redact_text("Address: 12/4 Example Lane, Test Nagar, Mumbai 400001")
        self.assertNotIn("Example Lane", out)

    def test_lowercase_pan_is_redacted(self):
        out = rsf.redact_text("pan is abcpe1234f")
        self.assertNotIn("abcpe1234f", out)

    def test_lowercase_ifsc_is_redacted(self):
        out = rsf.redact_text("ifsc hdfc0001234")
        self.assertNotIn("hdfc0001234", out)

    def test_mixed_separator_aadhaar_is_redacted(self):
        out = rsf.redact_text("Aadhaar 2345 6789-0123 linked")
        self.assertNotIn("2345 6789-0123", out)

    def test_redaction_is_idempotent(self):
        once = rsf.redact_text("PAN ABCPE1234F, a/c 50100234567891")
        twice = rsf.redact_text(once)
        self.assertEqual(once, twice)


class TestRedactionCLI(unittest.TestCase):
    def test_cli_in_out_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "raw.csv"
            dst = Path(td) / "safe.csv"
            src.write_text("name,pan\nTest Person,ABCPE1234F\n", encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "redact_sensitive_fields.py"),
                 "--in", str(src), "--out", str(dst)],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            redacted = dst.read_text(encoding="utf-8")
            self.assertNotIn("ABCPE1234F", redacted)


if __name__ == "__main__":
    unittest.main()
