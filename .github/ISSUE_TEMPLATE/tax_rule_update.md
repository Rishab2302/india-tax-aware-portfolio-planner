---
name: Tax rule update
about: A Finance Act changed rates/thresholds, or a new financial year needs support
title: "[tax-rules] FY "
labels: tax-rules
---

## Financial year affected

<!-- e.g. FY 2026-27 (AY 2027-28) -->

## What changed / what needs to be added

<!-- Rates, thresholds, holding periods, set-off rules, transition dates.
     If a rate changes mid-year, state the exact cutoff date. -->

## Official sources (required)

<!-- Only incometaxindia.gov.in or the Finance Act text. Blog posts and
     news articles are not sufficient to encode a rule. -->

- Section 111A:
- Section 112A:
- Other:

## Proposed FY_RULES entry

```python
"20XX-XX": {
    "assessment_year": "...",
    "stcg_111a_rate": ...,
    "ltcg_112a_rate": ...,
    "ltcg_112a_exemption": ...,
    ...
},
```

## Checklist (see CONTRIBUTING.md)

- [ ] Every figure has an official source linked above
- [ ] `references/india-tax-rules.md` section drafted
- [ ] Engine test fixture planned for the new FY
- [ ] README supported-years table + CHANGELOG updates included
