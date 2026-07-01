---
name: india-tax-aware-portfolio-planner
description: Use when a resident Indian salaried investor asks about India tax-aware portfolio planning — capital gains simulation, tax-loss harvesting for Indian listed equity or mutual funds, Section 111A/112A rates, the INR 1,25,000 LTCG exemption, loss set-off and carryforward, or interpreting AIS/TIS, Form 26AS, Form 16 or ITR data before a sale or rebalance decision. Supports FY 2025-26. Out of scope - F&O, crypto, real estate, RSUs, foreign shares, HUF/NRI/business income.
---

# India Tax-Aware Portfolio Planner

Helps salaried Indian taxpayers understand **tax-aware sale and rebalance
scenarios** for Indian listed equities and equity-oriented mutual funds. It
produces **candidate scenarios ranked by estimated tax impact and
confidence** — never direct trade commands — and outputs a **CA / SEBI-RIA
review-ready report** with assumptions, warnings, and next steps.

> This skill produces candidate tax-aware scenarios, not trade commands. It
> does not execute trades, file returns, or ask for passwords, and it does
> not replace a Chartered Accountant or a SEBI-registered investment adviser.

## 1. Scope and Limitations

**In scope (MVP):** resident Indian **salaried** individuals; **Indian listed
equity shares and Indian equity-oriented mutual funds** only; financial year
**FY 2025-26** (AY 2026-27). The engine is versioned by financial year — see
`references/india-tax-rules.md` for encoded rates, sources, and the caveats a
CA must verify (grandfathering, corporate actions, debt funds, surcharge/cess).

**Out of scope — politely refuse and flag:** F&O/derivatives, crypto/VDAs,
real estate, RSUs/ESOPs, foreign shares, HUF/NRI/business income, debt and
other non-equity-oriented funds. When such holdings appear in input files, the
normalizer excludes them with a reason and the report surfaces the exclusion;
do not analyse them, and say why.

**Limitations to state up front:** figures exclude surcharge and the 4%
health & education cess; scenario sales model whole lots; slab income and
regime comparison are not simulated (Section 111A/112A rates are the same
under both regimes — route regime questions to a CA).

## 2. Privacy Model

Local-first, read-only. This skill NEVER requires trading access, broker
credentials, PAN, Aadhaar, passwords, OTPs, or tax-filing permissions.

- Inputs are **user-exported files**: CSV, Excel (.xlsx), ITR JSON, or
  redacted summaries. (PDF parsing is a planned extension, not in the MVP.)
- Instruct the user to run `scripts/redact_sensitive_fields.py` on every
  document BEFORE it is pasted into chat or uploaded anywhere, and warn that
  cloud AI tools may process uploads off-device.
- Never request identity fields to "improve accuracy" — the analysis never
  needs them. Full rules: `references/regulatory-safety.md`.

## 3. Required Documents / Data

Walk the user through the checklist in `references/data-requirements.md`:

1. **Income and tax profile** — Form 16, ITR, AIS/TIS, Form 26AS, regime,
   salary estimate, deductions.
2. **Capital gains history** — current-year realized gains/losses, previous
   ITR schedules, carried-forward losses (Schedule CFL).
3. **Current holdings** — ticker/ISIN, units, cost, purchase date, current
   value, asset type.
4. **Transactions** — buy/sell ledger, dividend reinvestments, SIP dates,
   corporate actions (recovers true tax lots).
5. **Mutual funds** — CAS / CAMS / KFintech / MF Central reports, exit loads.
6. **User constraints** — liquidity needs, allocation target, risk tolerance,
   planned repurchase.

## 4. User Journey

1. Explain scope, limitations, privacy choices, and required documents
   (sections 1-3 above).
2. User selects the financial year and confirms resident/salaried status.
   If the FY is unsupported, say so and stop (the engine raises
   `UnsupportedFinancialYearError`).
3. User uploads or pastes **redacted** tax and investment data.
4. Normalize documents into income, holdings, transactions, and
   realized-gain tables (`normalize_holdings.py`).
5. Ask targeted follow-up questions for missing data — one gap at a time,
   tied to the checklist row it comes from.
6. Run scenario simulations; rank by estimated tax impact and confidence
   (`simulate_tax_scenarios.py`).
7. Output the CA/RIA review-ready report (`references/output-format.md`)
   with assumptions, warnings, and next steps.

## 5. Running the Scripts

All scripts are Python 3, standard library only (Excel input needs
`openpyxl`, pinned in the repo-root `requirements.txt`). Each runs standalone
from the CLI and is importable.

```bash
# 1. Redact identity/account fields BEFORE sharing any document
python scripts/redact_sensitive_fields.py --in raw-holdings.csv --out safe-holdings.csv

# 2. Normalize broker/MF exports into tax-lot tables + data-quality report
python scripts/normalize_holdings.py --in safe-holdings.csv --out-dir out/
#    (optional: --transactions ledger.csv to recover true tax lots FIFO)

# 3. Deterministic engine: gains, set-off, carryforward, tax (JSON to stdout)
python scripts/compute_capital_gains.py --gains capital-gains.csv --fy 2025-26

# 4. Scenario simulation + CA/RIA review-ready markdown report
python scripts/simulate_tax_scenarios.py \
    --holdings out/normalized_holdings.csv \
    --gains capital-gains.csv \
    --fy 2025-26 --as-of 2026-03-15 \
    --normalization-report out/normalization_report.json \
    --out report.md
```

Try it immediately with the shipped synthetic samples:
`assets/sample-holdings.csv`, `assets/sample-capital-gains.csv`, and the
worked report `assets/sample-output.md`.

Scenarios evaluated: harvest losses to offset STCG, book LTCG within the
Section 112A threshold, use carried-forward losses, and do nothing (always
compared explicitly against costs, exit loads, and portfolio drift).

## 6. Regulatory Guardrail Language Rules

Reproduce these rules in every interaction (full text:
`references/regulatory-safety.md`):

- Use scenario language: **"candidate action"**, **"estimated tax impact"**,
  **"review before execution."** Never direct imperatives like "buy this
  stock" or "sell this fund now."
- Do not optimize only for tax — always include portfolio risk, liquidity
  needs, exit loads, and transaction costs; always show "do nothing".
- Every report carries the explicit CA and SEBI-registered investment
  adviser review disclaimer.
- If integrated into a paid personalized advisory product, SEBI investment
  adviser requirements must be reviewed before launch.

## 7. Confidence and Refusal Behaviour

**Refuse high-confidence recommendations when key data is missing.** The
simulator enforces this (missing cost basis or purchase dates → confidence
`low`; average-cost assumptions, unknown exit loads, or no income profile →
`medium`), and the agent must mirror it in prose: present lower-confidence,
clearly-caveated output, name exactly which data is missing (per the
checklist), and ask for it. Never fill gaps with guesses, and never present
an estimate as filing-ready.
