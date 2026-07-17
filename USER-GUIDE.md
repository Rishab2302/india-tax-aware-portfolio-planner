# User Guide — India Tax-Aware Portfolio Planner

This guide walks you, the end user, through using this skill from start to
finish: what to gather, where to get it, how to run the analysis, and what to
do with the report it produces.

> **Before anything else:** this tool produces **candidate scenarios with
> estimated tax impact for discussion purposes only**. It is not investment
> advice, not tax advice, and not a recommendation to transact. Its output is
> designed to be **taken to a Chartered Accountant (CA) and/or a
> SEBI-registered investment adviser (RIA)** — that review is part of the
> workflow, not optional fine print.

---

## 1. Who this is for, and what you'll get

You are a **resident Indian salaried individual** holding **Indian listed
equity shares and/or equity-oriented mutual funds**, and you are wondering
things like:

- "I have gains this year — can my loss-making holdings reduce the tax?"
- "Should I book some long-term gains within the ₹1,25,000 exemption before
  March?"
- "I have carried-forward losses from earlier years — are they being used?"
- "Is acting even worth it after brokerage, STT and exit loads?"

What you get at the end is a **markdown report** that ranks four candidate
scenarios — *harvest losses*, *book LTCG within the Section 112A exemption*,
*use carried-forward losses*, and *do nothing* — each with estimated tax
saved, estimated transaction costs, net benefit, a confidence level, risks,
and warnings. The report is structured for a CA/RIA to review line by line.

**Currently supported financial year: FY 2025-26 (AY 2026-27) only.** The
tool will refuse other years rather than guess.

## 2. What you need before you start

### Software

| Requirement | Notes |
|---|---|
| Python 3.10+ | 3.10–3.13 are tested. Check with `python3 --version` |
| The skill installed | See the [README](README.md#install) — copy the skill folder into `~/.claude/skills/` (Claude) or `~/.codex/skills/` (Codex) |
| `openpyxl` (optional) | Only if your exports are Excel `.xlsx` files: `pip install -r requirements.txt`. CSV and JSON need nothing extra |

### Documents and where to get them

You do not need all of these — but each one you supply raises the confidence
of the analysis, and each one you skip produces an explicit warning instead.
Everything is a file **you export yourself**; the tool never connects to any
account.

| # | What | Where to get it | Why the tool needs it |
|---|---|---|---|
| 1 | **Holdings export** (ticker/ISIN, units, buy date, buy price, current price) | Your broker's back office / console — e.g. the holdings download in Zerodha Console, Groww, Upstox, Angel One, or your bank broker's portal. CSV or Excel | The core input: classifies each lot as short/long term and simulates sale scenarios. **Practically required** |
| 2 | **This year's realized gains/losses** (tradebook or realized P&L statement) | Same broker back office — "Tradebook", "P&L", or "Tax P&L" report for FY 2025-26; for mutual funds, the redemption statement | Establishes your baseline tax and what set-off room your gains/losses leave |
| 3 | **Carried-forward losses** (Schedule CFL of your last filed ITR) | Income Tax e-filing portal — [incometax.gov.in](https://www.incometax.gov.in) → e-File → Income Tax Returns → View Filed Returns → download the ITR; Schedule CFL lists losses by assessment year | Prior-year losses can offset this year's gains, and some expire — the tool tracks the 8-assessment-year window |
| 4 | **AIS / TIS** (Annual Information Statement) | e-filing portal → Services → Annual Information Statement ([about AIS](https://www.incometaxindia.gov.in/annual-information-statement)) | Cross-check that the gains you feed in match what the department already sees |
| 5 | **Form 26AS** | e-filing portal → e-File → Income Tax Returns → View Form 26AS ([about 26AS](https://www.incometaxindia.gov.in/view-your-tax-credit)) | Same cross-check purpose, for TDS and reported transactions |
| 6 | **Form 16** and your regime choice (old/new), approximate salary, deductions | Form 16 from your employer (usually by mid-June); regime is what you opted for | Context only — special 111A/112A rates are the same in both regimes, but the report records your profile for the CA discussion |
| 7 | **Mutual fund CAS** (consolidated account statement) and exit-load terms | [CAMS](https://www.camsonline.com) or [KFintech](https://mfs.kfintech.com) email-CAS request, or [MF Central](https://www.mfcentral.com); exit-load terms are in the scheme information document on the AMC's site | MF purchase dates/NAVs per instalment, and exit loads — which can wipe out a tax benefit entirely |
| 8 | **Transaction ledger** (every buy/sell/SIP instalment/dividend reinvestment) | Broker tradebook covering the full holding period, or the CAS transaction section | Optional but powerful: lets the tool rebuild **true tax lots FIFO** instead of trusting average-cost figures |
| 9 | **Your constraints** (cash needs, target allocation, planned repurchase) | You | Keeps the tool from proposing tax-optimal actions that hurt the actual portfolio |

**What you must NOT provide, ever:** PAN, Aadhaar, passwords, OTPs, broker
login credentials, or any account access. The tool never asks for them and
never needs them — Step 1 of the workflow strips them out of your documents.

## 3. Two ways to use the skill

**A. Conversationally (recommended).** With the skill installed, ask your
assistant something like *"help me plan tax-loss harvesting for my Indian
equity portfolio for FY 2025-26"*. The skill loads, walks you through the
document checklist above, tells you to redact first, runs the scripts on your
files, asks targeted follow-up questions for anything missing, and produces
the report.

**B. Directly from the command line.** Every step below is a standalone
script — you can run the whole pipeline yourself without any AI assistant.
The commands shown use the shipped synthetic samples; substitute your own
files.

## 4. The workflow, step by step

Run everything from inside the skill folder (the directory containing
`SKILL.md`).

### Step 0 — Dry run on the samples (2 minutes)

Before touching your real data, run the [README Quickstart](README.md#quickstart-against-the-shipped-synthetic-samples)
against the synthetic sample files and open the resulting report next to
[`assets/sample-output.md`](india-tax-aware-portfolio-planner/assets/sample-output.md).
Now you know exactly what you're working toward.

### Step 1 — Redact every document first

```bash
python scripts/redact_sensitive_fields.py --in my-raw-holdings.csv --out safe-holdings.csv
```

This strips PAN, Aadhaar, TAN, IFSC codes, account numbers, emails, phone
numbers, and labelled address/employer lines, and prints a count of what it
removed. Do this to **every** file before it goes anywhere — especially
before pasting anything into an AI chat, since cloud AI tools may process
uploads off-device. Skim the output file yourself afterwards; the redactor is
deliberately aggressive, but no pattern list is perfect.

### Step 2 — Prepare and normalize your holdings

Your broker's holdings export usually works as-is: the normalizer understands
common column names (`Symbol`, `Qty`, `Purchase Dt`, `Buy Price`, `Avg Cost`,
`LTP`, `NAV`, …). A minimal hand-made CSV looks like
[`assets/sample-holdings.csv`](india-tax-aware-portfolio-planner/assets/sample-holdings.csv):

```csv
Symbol,Name,Category,Qty,Purchase Dt,Buy Price,LTP,Exit Load %,Exit Load Days
RELIANCE,Reliance Industries Ltd,Equity,40,2023-11-14,2310.50,2985.00,,
QSMALL-DG,Quantflow Small Cap Fund,Equity Mutual Fund,850.412,2025-11-20,182.44,171.05,1.0,365
```

```bash
python scripts/normalize_holdings.py --in safe-holdings.csv --out-dir out/
# with a full buy/sell ledger (recovers true FIFO tax lots — strongly recommended):
python scripts/normalize_holdings.py --in safe-holdings.csv --transactions ledger.csv --out-dir out/
```

This writes `out/normalized_holdings.csv` (one row per tax lot) and
`out/normalization_report.json`. Read the printed warnings: they tell you
which rows were excluded as out of scope (F&O, crypto, debt funds, …) and
which lots have quality problems (missing dates, average-cost assumptions).

### Step 3 — Record this year's realized gains and carried-forward losses

Build one CSV in the format of
[`assets/sample-capital-gains.csv`](india-tax-aware-portfolio-planner/assets/sample-capital-gains.csv),
from your tradebook (rows with `record_type=realized`) and your last ITR's
Schedule CFL (rows with `record_type=carryforward`):

```csv
record_type,instrument_id,asset_type,units,purchase_date,sale_date,cost_per_unit,sale_price_per_unit,transfer_expenses,stt,exit_load,loss_type,origin_ay,amount
realized,WIPRO,equity,400,2025-01-15,2025-07-22,295.00,338.50,95.00,48.90,0,,,
carryforward,,,,,,,,,,,LTCL,2024-25,18000
```

You can sanity-check this file on its own — the engine prints a JSON
assessment (gains, set-off ledger, tax, remaining carryforward):

```bash
python scripts/compute_capital_gains.py --gains my-gains.csv --fy 2025-26
```

### Step 4 — Run the scenario simulation

```bash
python scripts/simulate_tax_scenarios.py \
    --holdings out/normalized_holdings.csv \
    --gains my-gains.csv \
    --fy 2025-26 --as-of 2026-03-15 \
    --regime new --salary-income 1800000 \
    --normalization-report out/normalization_report.json \
    --out my-report.md
```

- `--as-of` is the hypothetical action date (defaults to today, clamped into
  the FY). Running this in February/March with an end-of-FY date is the
  typical use.
- `--regime`, `--salary-income`, `--deductions` are optional profile context;
  omitting them lowers confidence with a warning rather than failing.

### Step 5 — Read the report, then take it to a professional

The report always has six sections:

1. **Assumptions** — the exact rates, set-off ordering, cost model, and
   simplifications used. Your CA verifies these first.
2. **Input Summary (Redacted)** — what the tool understood from your data,
   including a per-lot table and any out-of-scope exclusions. If this doesn't
   match reality, fix the inputs before reading further.
3. **Scenario Comparison** — the ranked table: tax saved vs costs vs net
   benefit vs confidence.
4. **Scenario Details** — per scenario: the candidate actions, key figures,
   risks, warnings.
5. **Missing Data & Warnings** — every gap the tool found. Each line here is
   something you can fix (see the table in Section 2) to raise confidence.
6. **Review Before Execution** — the CA/RIA review checklist.

**How to read confidence:** `high` means complete lot-level data;
`medium` means something soft is assumed (average cost, unknown exit load, no
income profile); `low` means key data is missing (cost basis or purchase
dates) and the numbers materially understate or cannot classify some lots.
The tool never hides a gap to look more certain — and neither should you when
presenting this to your CA.

**Then:** book time with your CA (verify computation, grandfathering,
corporate actions, filing positions) and, for portfolio impact, a SEBI-RIA.
Bring the report plus your AIS/TIS, Form 26AS, contract notes, and CAS so
they can cross-check against official records.

## 5. What this skill will refuse to do

- Analyze **F&O/derivatives, crypto/VDAs, real estate, RSUs/ESOPs, foreign
  shares, debt funds, or HUF/NRI/business income** — such rows are excluded
  with a stated reason and surfaced in the report for your CA instead.
- Support financial years other than **FY 2025-26** (more are added after
  each Finance Act).
- Parse **PDFs** (contract notes, CAS PDFs) — export CSV/Excel instead, or
  request the account statement in Excel from the RTA/broker.
- Give a "just do this" answer. Every output is a candidate for review;
  surcharge and the 4% cess are not modeled, and whole lots (not partial
  sales) are simulated.
- Ask for, or work with, credentials or identity numbers.

## 6. Quick troubleshooting

| Symptom | Fix |
|---|---|
| `error: Financial year '…' is not supported` | Only `--fy 2025-26` works in this release |
| `error: unsupported input format '.pdf'` | Export CSV/XLSX/JSON from your broker/RTA instead |
| Excel file rejected | `pip install -r requirements.txt` (installs `openpyxl`), or save the sheet as CSV |
| Report confidence stuck at `low` | Section 5 of the report names the missing fields — usually purchase dates or cost basis; supplying the transaction ledger (`--transactions`) fixes most of it |
| A holding is missing from the analysis | Check `normalization_report.json` — it was probably excluded as out of scope, with the reason recorded |
| Dates fail to parse | Use ISO `YYYY-MM-DD` or common Indian formats (`DD-MM-YYYY`, `DD/MM/YYYY`, `DD-Mon-YYYY`) |

Found a bug or need a broker format supported? Open an issue — templates for
bug reports, tax-rule updates and parser requests are provided in the
repository.
