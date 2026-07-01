# Report Contract — CA / SEBI-RIA Review-Ready Output

`scripts/simulate_tax_scenarios.py` (`build_report`) emits exactly this
structure, and `assets/sample-output.md` is a filled-in example of it. Any
change to the structure below must update all three places together (contract,
generator, sample) plus the report tests in `tests/test_scenarios.py`.

## Structure

```markdown
# India Tax-Aware Portfolio Scenario Report

**Financial year:** FY <fy> (AY <ay>) | **As-of date:** <date> |
**Engine:** v<version> (FY-versioned) | **Overall confidence:** <high|medium|low>

## 1. Assumptions
- Rates and thresholds actually used (from the FY_RULES registry), the
  holding-period test, the set-off ordering, what is NOT modeled (surcharge,
  cess), how STT/exit loads are treated, the transaction-cost model, the
  whole-lot simplification, and the tax-regime note.

## 2. Input Summary (Redacted)
- Counts and totals only for identity-adjacent data: lots by type, realized
  sales with STCG/STCL/LTCG/LTCL totals, brought-forward losses remaining,
  baseline estimated liability, profile facts provided.
- A per-lot table (instrument-level data, no personal identifiers).
- An "Out-of-scope holdings (excluded from analysis)" table whenever the
  normalizer excluded rows: | Instrument | Reason |.

## 3. Scenario Comparison
| Rank | Scenario | Est. tax saved (INR) | Est. costs (INR) | Net benefit (INR) | Confidence |

## 4. Scenario Details
One subsection per scenario, in rank order:
### <Title> (`<name>`) — confidence: <level>
- Candidate actions (scenario language, never imperatives)
- Estimated tax saved / costs / net benefit
- Key figures (loss realised, gains booked, thresholds, carryforward effects)
- Risks
- Warnings

## 5. Missing Data & Warnings
- Every data-quality warning, clamp note, expiry alert and exclusion note,
  deduplicated. If none: "None identified from the supplied data."

## 6. Review Before Execution
The disclaimer footer. It must state: every item is a candidate action with
an estimated tax impact; review before execution; the tool does not execute
trades or file returns; verify with a Chartered Accountant; review portfolio
impact with a SEBI-registered investment adviser; re-check against official
records (AIS/TIS, Form 26AS, contract notes, CAS); not investment advice.
```

## Hard requirements

- Section headers are exact (`## 1. Assumptions` ... `## 6. Review Before
  Execution`) — tests assert on them.
- The strings "Chartered Accountant" and "SEBI-registered investment adviser"
  must appear.
- Scenario wording uses "candidate action", "estimated tax impact", "review
  before execution" (see `regulatory-safety.md`). Candidate actions never
  start with an imperative "Buy"/"Sell".
- Amounts are written as INR with thousands separators (no currency symbol,
  for terminal portability).
- Missing data produces warnings and lowered confidence — never silent
  omissions.
