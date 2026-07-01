# Data Requirements Checklist

The skill must walk the user through this checklist before simulating
anything, and must **refuse high-confidence recommendations when key data is
missing** — falling back to clearly-caveated, lower-confidence output with
explicit warnings instead (see `SKILL.md` and the confidence model in
`scripts/simulate_tax_scenarios.py`).

All inputs are **user-exported and locally processed**: CSV, Excel (.xlsx),
ITR JSON, or redacted summaries. Never PAN, Aadhaar, passwords, broker
credentials, or OTPs. Run `scripts/redact_sensitive_fields.py` on every
document before it is shared anywhere.

## The checklist

| Category | Documents / fields | Why it is needed |
|---|---|---|
| **Income and tax profile** | Form 16, ITR, AIS/TIS, Form 26AS, old/new regime choice, salary estimate, deductions | Estimate taxable income, TDS, regime assumptions, and the interaction with special-rate capital-gains income |
| **Capital gains history** | Current-year realized gains/losses, previous ITR capital-gains schedules, carried-forward losses (Schedule CFL) | Identify set-off opportunities and the remaining carryforward (and what expires when) |
| **Current holdings** | Ticker/ISIN, units, cost, purchase date, current value, asset type | Classify STCG vs LTCG per lot and simulate sale scenarios |
| **Transactions** | Buy/sell ledger, dividend reinvestments, SIP dates, corporate actions | Recover true tax lots and prevent inaccurate average-cost assumptions |
| **Mutual funds** | CAS, CAMS/KFintech/MF Central reports, exit-load data where available | Model MF redemption tax impact and transaction costs (exit loads can wipe out a tax benefit) |
| **User constraints** | Liquidity needs, asset-allocation target, risk tolerance, planned repurchase | Avoid tax-only optimization that harms the portfolio's actual objectives |

## What "key data is missing" means in practice

The simulator degrades confidence and warns (never crashes, never overstates):

| Missing | Effect |
|---|---|
| Cost basis for a lot | Lot excluded from scenario savings; overall confidence -> **low** |
| Purchase date for a lot | STCG/LTCG cannot be classified; confidence -> **low** |
| Only average cost available | `average_cost_assumed` flag; confidence -> **medium**; ask for the transaction ledger |
| Exit load for an MF | Costs may be understated; confidence -> **medium** |
| Income/regime profile | Slab, rebate and surcharge interactions not modeled; confidence -> **medium** |

## Normalized schemas (produced by `scripts/normalize_holdings.py`)

**Holdings (one row per tax lot, `schema_version` 1):**
`lot_id, instrument_id, isin, name, asset_type, units, purchase_date,
cost_per_unit, current_price_per_unit, exit_load_pct (decimal fraction),
exit_load_min_days, cost_basis_quality, source`

**Realized gains + carryforward CSV (consumed by the engine and simulator):**
- `record_type=realized`: `instrument_id, asset_type, units, purchase_date,
  sale_date, cost_per_unit, sale_price_per_unit, transfer_expenses, stt,
  exit_load`
- `record_type=carryforward`: `loss_type (STCL|LTCL), origin_ay, amount`

See `assets/sample-holdings.csv` and `assets/sample-capital-gains.csv` for
worked synthetic examples.
