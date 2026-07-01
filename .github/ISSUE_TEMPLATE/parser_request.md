---
name: Parser request
about: Support a new broker/MF export format in normalize_holdings.py
title: "[parser] "
labels: parser
---

## Source of the export

- Vendor / platform (broker, RTA, MF Central, etc.):
- File type (CSV / XLSX / JSON / PDF):
- How a user obtains it (menu path or report name):

## Columns / structure

<!-- List the headers exactly as they appear. If it's only a header-name
     difference, extending HEADER_ALIASES may be enough — no new parser needed. -->

## Synthetic example (required)

```text
(paste 3-5 rows you have FABRICATED yourself in the vendor's format.
NEVER paste a real statement, even partially — synthetic data only.)
```

## Out-of-scope rows

<!-- Does this format ever contain F&O / debt funds / foreign assets?
     How can the parser recognize them so they are excluded politely? -->

## Checklist (see CONTRIBUTING.md)

- [ ] Example above is 100% synthetic
- [ ] Lot-level data is available (or ledger data for FIFO recovery) — note if only average cost exists
- [ ] I can help test a branch against more synthetic samples
