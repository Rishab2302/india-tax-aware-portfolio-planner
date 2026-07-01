# Contributing

Thanks for helping keep this skill accurate and useful. Two contribution
paths matter most: **tax-rule updates for new financial years** and
**broker/MF parser additions**. Both have hard requirements below.

## Ground rules (all contributions)

1. **Deterministic and local-first.** Scripts stay Python 3, standard library
   wherever possible; new dependencies need a strong justification and must be
   pinned in `requirements.txt` (keep the list tiny).
2. **Synthetic data only.** Never commit anything resembling a real person's
   tax document, PAN, Aadhaar, account number, or broker export.
3. **Tests are mandatory.** `python -m unittest discover -s tests -v` must
   pass; CI runs it on every push and PR.
4. **Regulatory language is a hard constraint.** Scenario wording rules in
   `india-tax-aware-portfolio-planner/references/regulatory-safety.md`
   (candidate action / estimated tax impact / review before execution; no
   imperatives; CA + SEBI-RIA disclaimers) apply to every output you touch.

## Adding or adjusting tax rules for a financial year

Rates and thresholds live in **exactly one place**: the `FY_RULES` registry at
the top of
`india-tax-aware-portfolio-planner/scripts/compute_capital_gains.py`.
Calculators never hard-code rates inline.

Checklist for a new FY (open an issue with the `tax_rule_update` template first):

1. Add one `FY_RULES["<yyyy>-<yy>"]` entry: assessment year, FY window dates,
   Section 111A rate, Section 112A rate + exemption, long-term months,
   carryforward window, and a `rate_note` citing the applicable Finance Act.
2. Cite **official sources** (incometaxindia.gov.in) for every figure, and add
   a dated section to
   `india-tax-aware-portfolio-planner/references/india-tax-rules.md`
   mirroring the entry, including any transition dates within the year.
3. If a rate changes mid-year (as on 23 July 2024), model the FY's applicable
   treatment explicitly and document the cutoff in both places.
4. Add at least one engine test fixture for the new FY in `tests/`
   (assessment-level expected numbers, not just rates).
5. Update the supported-years table in `README.md` and add a `CHANGELOG.md`
   entry.
6. Do NOT change prior-year entries except to fix a documented error — the
   registry is history, not just configuration.

## Contributing a broker/MF parser

The extension point is `_read_rows()` in
`india-tax-aware-portfolio-planner/scripts/normalize_holdings.py`: a parser
is any function that yields **raw row dicts** (vendor headers preserved) for
`normalize_rows()` to canonicalize.

1. Open an issue with the `parser_request` template describing the format
   (vendor, file type, columns) — attach a **synthetic** example you created
   yourself, never a real statement.
2. Prefer extending `HEADER_ALIASES` when the vendor is CSV/XLSX with
   different column names — that usually needs no new parser at all.
3. New file formats (e.g. PDF contract notes / CAS) must:
   - be pure functions from file path to raw row dicts,
   - fail loudly with a clear message on unrecognized layouts (never guess
     silently),
   - come with synthetic fixtures + tests covering at least: happy path,
     missing columns, and an out-of-scope asset row.
4. Keep out-of-scope detection intact: excluded assets must surface in
   `normalization_report.json` with polite reasons, not disappear.

## Pull request checklist

- [ ] Tests added/updated and passing locally (`python -m unittest discover -s tests -v`)
- [ ] No real personal data anywhere (fixtures are synthetic)
- [ ] Rates/thresholds only in `FY_RULES` (no inline constants)
- [ ] References updated when behavior or rules changed
- [ ] `CHANGELOG.md` entry added
- [ ] Report wording still satisfies `regulatory-safety.md`
