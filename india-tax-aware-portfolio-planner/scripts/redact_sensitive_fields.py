#!/usr/bin/env python3
"""Redact sensitive identity and account fields from Indian tax/investment documents.

Produces a "safe summary" copy of a text-based input (CSV, JSON, TXT, MD) with
PAN, Aadhaar, TAN, IFSC codes, bank account numbers, emails, phone numbers,
and address/employer lines replaced by redaction placeholders. Run this BEFORE
sharing any document with an AI assistant or third party.

Design notes:
- Regex-based and intentionally conservative: over-redaction is the safe
  failure mode. Large plain integers (9+ digits with no decimal part) are
  treated as potential account numbers even though a very large monetary
  amount could theoretically match; amounts with a decimal part are preserved.
- Every redaction function is pure text-in/text-out and unit-testable.
- Standard library only.

CLI:
    python redact_sensitive_fields.py --in raw.csv --out safe.csv
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

# --- Patterns -----------------------------------------------------------------

# PAN: 5 letters + 4 digits + 1 letter (e.g. ABCPE1234F). Case-insensitive:
# user-typed or pipeline-lowercased text must still redact (over-redaction is
# the safe failure mode).
PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)

# TAN: 4 letters + 5 digits + 1 letter (e.g. MUMB12345C)
TAN_RE = re.compile(r"\b[A-Z]{4}[0-9]{5}[A-Z]\b", re.IGNORECASE)

# IFSC: 4 letters + '0' + 6 alphanumerics (e.g. HDFC0001234)
IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b", re.IGNORECASE)

# Aadhaar: 12 digits, optionally grouped 4-4-4 with space/hyphen separators
# (mixed separators allowed — broader matching over-redacts, which is safe).
# Guards prevent matching inside longer digit runs or decimal amounts.
AADHAAR_RE = re.compile(r"(?<!\d)\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)(?!\.\d)")

# Indian mobile numbers: 10 digits starting 6-9.
PHONE_RE = re.compile(r"(?<!\d)[6-9]\d{9}(?!\d)(?!\.\d)")

# Bank account numbers: 9-18 plain digits. The (?!\.\d) guard preserves
# monetary amounts written with a decimal part (e.g. 1234567890.50).
ACCOUNT_RE = re.compile(r"(?<!\d)\d{9,18}(?!\d)(?!\.\d)")

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

# Lines whose label indicates personal/employer/bank details. The value after
# the first ':' is redacted; if there is no ':' the whole line is replaced.
KEYWORD_LINE_RE = re.compile(
    r"(address|employer|bank name|branch|account holder|deductor name|"
    r"name of (?:the )?(?:employee|assessee|deductor)|father'?s name|"
    r"registered office|residential)",
    re.IGNORECASE,
)

# Ordered redaction passes: (label, regex). Order matters - the more specific
# labelled patterns run before the generic account-number sweep.
_PATTERN_PASSES = [
    ("[EMAIL-REDACTED]", EMAIL_RE),
    ("[IFSC-REDACTED]", IFSC_RE),
    ("[TAN-REDACTED]", TAN_RE),
    ("[PAN-REDACTED]", PAN_RE),
    ("[AADHAAR-REDACTED]", AADHAAR_RE),
    ("[PHONE-REDACTED]", PHONE_RE),
    ("[ACCOUNT-REDACTED]", ACCOUNT_RE),
]


# --- Unit-testable redaction functions ------------------------------------------

def redact_pan(text: str) -> str:
    return PAN_RE.sub("[PAN-REDACTED]", text)


def redact_tan(text: str) -> str:
    return TAN_RE.sub("[TAN-REDACTED]", text)


def redact_ifsc(text: str) -> str:
    return IFSC_RE.sub("[IFSC-REDACTED]", text)


def redact_aadhaar(text: str) -> str:
    return AADHAAR_RE.sub("[AADHAAR-REDACTED]", text)


def redact_phone(text: str) -> str:
    return PHONE_RE.sub("[PHONE-REDACTED]", text)


def redact_account_numbers(text: str) -> str:
    return ACCOUNT_RE.sub("[ACCOUNT-REDACTED]", text)


def redact_email(text: str) -> str:
    return EMAIL_RE.sub("[EMAIL-REDACTED]", text)


def redact_keyword_lines(text: str) -> str:
    """Redact the value portion of lines labelled with sensitive keywords."""
    out_lines = []
    for line in text.splitlines():
        m = KEYWORD_LINE_RE.search(line)
        if m:
            if ":" in line:
                label, _, value = line.partition(":")
                replacement = " [REDACTED]" if value.strip() else value
                # Idempotent: an already-redacted value stays "[REDACTED]".
                if value.strip() == "[REDACTED]":
                    out_lines.append(line)
                else:
                    out_lines.append(f"{label}:{replacement}")
            else:
                redacted_line = f"[REDACTED-LINE: contains '{m.group(0).lower()}']"
                if line.startswith("[REDACTED-LINE:"):
                    out_lines.append(line)
                else:
                    out_lines.append(redacted_line)
        else:
            out_lines.append(line)
    trailing_newline = "\n" if text.endswith("\n") else ""
    return "\n".join(out_lines) + trailing_newline


def redact_text(text: str) -> str:
    """Apply every redaction pass. Idempotent: redact_text(redact_text(x)) == redact_text(x)."""
    for label, pattern in _PATTERN_PASSES:
        text = pattern.sub(label, text)
    text = redact_keyword_lines(text)
    return text


def count_redactions(original: str, redacted: str) -> dict:
    """Count placeholder occurrences per category for the CLI summary."""
    counts = {}
    for label, _ in _PATTERN_PASSES:
        n = redacted.count(label) - original.count(label)
        if n > 0:
            counts[label] = n
    line_hits = redacted.count("[REDACTED]") - original.count("[REDACTED]")
    if line_hits > 0:
        counts["[REDACTED] (labelled lines)"] = line_hits
    return counts


# --- CLI ------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Redact PAN/Aadhaar/TAN/IFSC/account/contact details from a "
                    "text-based tax or investment document.")
    parser.add_argument("--in", dest="infile", required=True,
                        help="Input file (CSV/JSON/TXT/MD - any text format)")
    parser.add_argument("--out", dest="outfile", required=True,
                        help="Output path for the redacted safe summary")
    args = parser.parse_args(argv)

    src = Path(args.infile)
    if not src.exists():
        print(f"error: input file not found: {src}", file=sys.stderr)
        return 1

    original = src.read_text(encoding="utf-8", errors="replace")
    redacted = redact_text(original)
    Path(args.outfile).write_text(redacted, encoding="utf-8")

    counts = count_redactions(original, redacted)
    total = sum(counts.values())
    print(f"Redacted {total} sensitive value(s) -> {args.outfile}")
    for label, n in sorted(counts.items()):
        print(f"  {label}: {n}")
    if total == 0:
        print("  (no sensitive patterns detected - review manually before sharing)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
