# India Tax-Aware Portfolio Planner (Claude / Codex skill)

A **local-first, read-only** AI-assistant skill that helps salaried Indian
taxpayers understand **tax-aware sale and rebalance scenarios** for Indian
listed equities and equity-oriented mutual funds: capital-gains simulation
(Section 111A / 112A), tax-loss harvesting, loss set-off and carryforward
planning, privacy redaction, and regulatory guardrails. It produces
**candidate scenarios ranked by estimated tax impact and confidence** — never
trade commands — and outputs a **CA / SEBI-RIA review-ready report**.

> ## ⚠️ Not financial advice
>
> This tool produces **candidate scenarios with estimated tax impact for
> discussion purposes only**. It is **not investment advice, not tax advice,
> and not a recommendation to transact**. Always review its output with a
> **Chartered Accountant (CA)** and/or a **SEBI-registered investment adviser
> (RIA)** before acting. It never executes trades, never files returns, and
> never asks for PAN, Aadhaar, passwords, or broker credentials.

**Repository:** `https://github.com/Rishab2302/india-tax-aware-portfolio-planner` *(placeholder — update after publishing)*

**New here?** The **[User Guide](USER-GUIDE.md)** walks through the full
workflow end to end — which documents to gather (and from which portal or
broker), how to prepare the input files, and how to read the report.

---

## What's inside

```
india-tax-aware-portfolio-planner/   <- the skill folder (install this)
├── SKILL.md                         <- agent entry point (scope, journey, guardrails)
├── references/                      <- FY-versioned tax rules, data checklist,
│                                       report contract, regulatory guardrails
├── scripts/                         <- 4 standalone, importable Python 3 CLIs
└── assets/                          <- 100% synthetic samples + worked report
tests/                               <- full test suite (8-case plan + unit tests)
.github/                             <- CI (runs tests on push/PR) + issue templates
```

The four scripts (Python 3, standard library; Excel input needs `openpyxl`):

| Script | Does |
|---|---|
| `redact_sensitive_fields.py` | Strips PAN/Aadhaar/TAN/IFSC/accounts/contacts from documents **before** anything is shared |
| `normalize_holdings.py` | Parses broker/MF CSV/XLSX/JSON exports into clean tax-lot tables; recovers lots FIFO from ledgers; excludes out-of-scope assets politely |
| `compute_capital_gains.py` | Deterministic engine: STCG/LTCG classification, 111A/112A tax, loss set-off, 8-AY carryforward — all rates from an FY-versioned registry |
| `simulate_tax_scenarios.py` | Ranks candidate scenarios (harvest losses, book LTCG within the 1.25L exemption, use carried-forward losses, do nothing) and emits the review-ready report |

## Privacy stance (local-first)

- Everything runs **on your machine** against **files you export yourself**
  (CSV / Excel / ITR JSON / redacted summaries). No network calls, no
  accounts, no credentials, no trading permissions.
- Run the redaction script on every document **before** pasting anything into
  an AI chat: cloud AI tools may process uploads off-device.
- All sample data in this repo is 100% synthetic.

## Install

The skill folder is `india-tax-aware-portfolio-planner/` (the directory
containing `SKILL.md`). Both loaders use the same folder.

**Claude-style skill loading (Claude Code):**

```bash
# personal skills directory
cp -r india-tax-aware-portfolio-planner ~/.claude/skills/
# or project-scoped:
cp -r india-tax-aware-portfolio-planner <your-project>/.claude/skills/
```

**Codex-style skill loading (Codex CLI):**

```bash
cp -r india-tax-aware-portfolio-planner ~/.codex/skills/
# ~/.agents/skills/ also works as a cross-runtime location on recent runtimes
```

Then ask your assistant something like *"plan tax-loss harvesting for my
Indian equity portfolio for FY 2025-26"* — the skill triggers on Indian
capital-gains / 111A / 112A / AIS / Form 26AS / carryforward topics.

**Python:** 3.10 or newer (CI tests 3.10–3.13). The only dependency is
optional, for Excel input:

```bash
pip install -r requirements.txt   # openpyxl, pinned
```

## Quickstart (against the shipped synthetic samples)

```bash
cd india-tax-aware-portfolio-planner

# 1. Redaction demo (run on your real docs before sharing them anywhere)
python scripts/redact_sensitive_fields.py --in assets/sample-holdings.csv --out /tmp/safe.csv

# 2. Normalize holdings into tax lots (+ out-of-scope exclusion report)
python scripts/normalize_holdings.py --in assets/sample-holdings.csv --out-dir /tmp/itpp

# 3. Deterministic gains/set-off/carryforward engine (JSON)
python scripts/compute_capital_gains.py --gains assets/sample-capital-gains.csv --fy 2025-26

# 4. Full scenario report (markdown)
python scripts/simulate_tax_scenarios.py \
    --holdings /tmp/itpp/normalized_holdings.csv \
    --gains assets/sample-capital-gains.csv \
    --fy 2025-26 --as-of 2026-03-15 \
    --regime new --salary-income 1800000 \
    --normalization-report /tmp/itpp/normalization_report.json \
    --out /tmp/itpp/report.md
```

The expected output of step 4 is checked in at
[`india-tax-aware-portfolio-planner/assets/sample-output.md`](india-tax-aware-portfolio-planner/assets/sample-output.md).

Run the test suite:

```bash
python -m unittest discover -s tests -v
```

## Supported financial years & update cadence

| FY | AY | Status |
|---|---|---|
| **2025-26** | 2026-27 | ✅ Supported (initial release) |

New financial years are added after each Finance Act, once rates are
verifiable against the Income Tax Department sources listed in
[`references/india-tax-rules.md`](india-tax-aware-portfolio-planner/references/india-tax-rules.md).
Rates live in a single FY-versioned registry
(`scripts/compute_capital_gains.py` → `FY_RULES`), so adding a year is a
one-place change plus tests — see [CONTRIBUTING.md](CONTRIBUTING.md).

## Scope (MVP)

- ✅ Resident Indian **salaried** individuals
- ✅ **Indian listed equity shares** and **equity-oriented mutual funds**
- ❌ Politely refused / excluded: F&O, crypto, real estate, RSUs/ESOPs,
  foreign shares, HUF/NRI/business income, debt funds
- ❌ PDF parsing (planned extension — see CONTRIBUTING.md)
- Figures exclude surcharge and the 4% health & education cess; a CA must
  verify edge cases (grandfathering, corporate actions, regime interplay).

## License

[MIT](LICENSE). Sample data is synthetic; official tax-rule sources are
cited inline in the references.
