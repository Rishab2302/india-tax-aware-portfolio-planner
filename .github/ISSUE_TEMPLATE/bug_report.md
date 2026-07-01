---
name: Bug report
about: A script crashes, computes a wrong number, or the report violates its contract
title: "[bug] "
labels: bug
---

## What happened

<!-- Clear description of the wrong behavior. If a number is wrong, show the
     expected computation (with the rule from references/india-tax-rules.md). -->

## Reproduction

- Script + exact command line:
- Financial year (`--fy`):
- Python version / OS:

```text
(paste the SYNTHETIC input rows that reproduce it — NEVER a real statement,
NEVER real PAN/Aadhaar/account data. Run scripts/redact_sensitive_fields.py
first if you started from a real file, then replace values with synthetic ones.)
```

## Expected vs actual

| | Value |
|---|---|
| Expected | |
| Actual | |

## Checklist

- [ ] Input data above is 100% synthetic
- [ ] I ran the test suite (`python -m unittest discover -s tests`) and it passes apart from this issue
- [ ] I checked the caveats in `references/india-tax-rules.md` (grandfathering, corporate actions, cess/surcharge are documented as out of scope)
