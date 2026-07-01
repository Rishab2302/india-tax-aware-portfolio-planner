# India Tax-Aware Portfolio Scenario Report

**Financial year:** FY 2025-26 (AY 2026-27) | **As-of date:** 2026-03-15 | **Engine:** v0.1.0 (FY-versioned) | **Overall confidence:** high

## 1. Assumptions

- STCG (Section 111A): 20.0%; LTCG (Section 112A): 12.5% above INR 125,000. Section 111A at 20% and Section 112A at 12.5% above INR 1,25,000 apply to transfers on or after 23 July 2024.
- Long-term means held MORE than 12 months (listed equity and equity-oriented mutual funds).
- Loss set-off: current-year STCL against STCG then LTCG; LTCL against LTCG only; brought-forward losses applied oldest-first after current-year losses; the 112A exemption applies after all set-off.
- Surcharge and the 4% health & education cess are NOT included in the modeled figures.
- STT and mutual-fund exit loads are counted as transaction costs, not as deductions from the taxable gain; brokerage/stamp/exchange/DP charges reduce the statutory gain when supplied with realized sales.
- Transaction-cost model (editable): equity brokerage 0.100% + 18% GST, STT 0.100% each side, round-trip repurchase assumed = True.
- Scenario sales model whole lots only (no partial-lot sales).
- Inputs indicate the **new tax regime**. The Section 111A/112A special rates modeled here are the same under both the old and new regimes; regime choice affects slab income, deductions, rebate and surcharge - compare regimes with your Chartered Accountant.

## 2. Input Summary (Redacted)

Instrument-level data only; identity fields should have been removed with `redact_sensitive_fields.py` before any document left your machine.

- Holdings: 7 tax lot(s) - 5 listed equity, 2 equity mutual fund.
- Realized sales this FY: 3 (STCG 17,305.00, STCL 4,860.00, LTCG 6,768.63, LTCL 0 INR).
- Brought-forward losses remaining after set-off: LTCL INR 11,231.37 (AY 2024-25).
- Baseline estimated liability: INR 989.00 (STCG tax 989.00, LTCG tax 0.00, 112A exemption used 0.00).
- Profile: salary income INR 1,800,000 (context only), new regime.

| Lot | Instrument | Type | Units | Purchase | Term (as-of) | Unrealised P&L (INR) |
|---|---|---|---|---|---|---|
| L001 | RELIANCE | equity | 40 | 2023-11-14 | long | 26,980.00 |
| L002 | TCS | equity | 25 | 2025-06-05 | short | -15,625.00 |
| L003 | INFY | equity | 60 | 2025-09-12 | short | 9,705.00 |
| L004 | HDFCBANK | equity | 35 | 2024-02-29 | long | 8,925.00 |
| L005 | NIFTYBEES | equity | 300 | 2024-07-01 | long | 10,890.00 |
| L006 | QSMALL-DG | equity_mf | 850.412 | 2025-11-20 | short | -9,686.19 |
| L007 | BLCHIP-DG | equity_mf | 1204.78 | 2023-08-10 | long | 42,829.75 |

**Out-of-scope holdings (excluded from analysis):**

| Instrument | Reason |
|---|---|
| BANKNIFTY-FUT | Futures & Options (F&O) / derivatives holdings are out of scope for this skill's MVP, which covers Indian listed equity shares and equity-oriented mutual funds only. This row was excluded from the analysis - please review it separately with your CA or adviser. |

## 3. Scenario Comparison

| Rank | Scenario | Est. tax saved (INR) | Est. costs (INR) | Net benefit (INR) | Confidence |
|---|---|---|---|---|---|
| 1 | Book LTCG within the Section 112A exemption | 9,799.17 | 1,216.86 | 8,582.31 | medium |
| 2 | Use carried-forward losses | 1,500.00 | 0.00 | 1,500.00 | high |
| 3 | Do nothing (baseline) | 0.00 | 0.00 | 0.00 | high |
| 4 | Harvest losses to offset gains | 989.00 | 1,863.45 | -874.45 | high |

## 4. Scenario Details

### Book LTCG within the Section 112A exemption (`book_ltcg_112a`) - confidence: medium

- Candidate action: booking the long-term gain of INR 42,830 on 1204.78 units of BLCHIP-DG within the Section 112A exemption - review before execution.
- Candidate action: booking the long-term gain of INR 26,980 on 40 units of RELIANCE within the Section 112A exemption - review before execution.
- Candidate action: booking the long-term gain of INR 10,890 on 300 units of NIFTYBEES within the Section 112A exemption - review before execution.
- Candidate action: booking the long-term gain of INR 8,925 on 35 units of HDFCBANK within the Section 112A exemption - review before execution.

Estimated tax saved INR 9,799.17; estimated costs INR 1,216.86; net benefit INR 8,582.31.

- lots: ['BLCHIP-DG', 'RELIANCE', 'NIFTYBEES', 'HDFCBANK']
- gains booked: 89,624.75
- additional tax now: 0.00
- threshold available: 125,000.00
- exemption used after: 78,393.38
- absorbed by loss setoff: 11,231.37

Risks:
- Repurchase price may differ from the sale price (gap risk).
- The INR 1,25,000 exemption is shared with every other 112A sale this FY - later sales reduce the available headroom.
- Exemption headroom interacts with brought-forward losses; the engine set-off applies losses before the exemption.

Warnings:
- The estimated saving is FUTURE tax avoided via a stepped-up cost basis; it assumes repurchase at the current price and realization of the exemption headroom this FY.
- INR 11,231.37 of the booked gains are absorbed by loss set-off; that portion carries no new saving here (the losses already had offset value - see the use_carried_forward_losses scenario).

### Use carried-forward losses (`use_carried_forward_losses`) - confidence: high

- Candidate action: confirming Schedule CFL of the previous ITR matches the carried-forward losses supplied, so the INR 14,268.63 set-off is claimed in AY 2026-27.
- Candidate action: realising additional eligible gains (up to INR 11,231.37) so remaining brought-forward losses are absorbed before they expire - review before execution.

Estimated tax saved INR 1,500.00; estimated costs INR 0.00; net benefit INR 1,500.00.

- loss absorbed: 14,268.63
- remaining carryforward: 11,231.37
- tax without carryforward: 2,489.00
- baseline tax: 989.00

Risks:
- Set-off is only available if the loss-year return was filed on time; verify Schedule CFL with your Chartered Accountant.

### Do nothing (baseline) (`do_nothing`) - confidence: high

- Candidate action: taking no portfolio action this FY; the current estimated Section 111A/112A liability stays INR 989.00.

Estimated tax saved INR 0.00; estimated costs INR 0.00; net benefit INR 0.00.

- baseline tax: 989.00
- reason: Provided for comparison: the leading alternative ('Book LTCG within the Section 112A exemption') shows an estimated net benefit of INR 8,582.31.

Risks:
- Unused 112A exemption headroom and expiring carried-forward losses lapse if never acted on.

### Harvest losses to offset gains (`harvest_losses`) - confidence: high

- Candidate action: realising the unrealised loss of INR 15,625 on 25 units of TCS before FY end - review before execution.
- Candidate action: realising the unrealised loss of INR 9,686 on 850.412 units of QSMALL-DG before FY end - review before execution.

Estimated tax saved INR 989.00; estimated costs INR 1,863.45; net benefit INR -874.45.

- lots: ['TCS', 'QSMALL-DG']
- loss realised: -25,311.19
- baseline tax: 989.00
- tax after scenario: 0.00
- additional carryforward created: 6,097.56

Risks:
- Market movement between this report and execution changes the numbers.
- India has no formal wash-sale rule for listed equity, but repurchase timing and intent should be reviewed with a Chartered Accountant.
- Portfolio drift if the sold positions are not re-established.

Warnings:
- Exit load of INR 1,454.63 applies to one or more mutual-fund lots and reduces the net benefit.
- INR 6,097.56 of harvested losses exceed this FY's gains; they carry forward (not counted as savings here) and require an on-time ITR filing.

## 5. Missing Data & Warnings

- The estimated saving is FUTURE tax avoided via a stepped-up cost basis; it assumes repurchase at the current price and realization of the exemption headroom this FY.
- INR 11,231.37 of the booked gains are absorbed by loss set-off; that portion carries no new saving here (the losses already had offset value - see the use_carried_forward_losses scenario).
- Exit load of INR 1,454.63 applies to one or more mutual-fund lots and reduces the net benefit.
- INR 6,097.56 of harvested losses exceed this FY's gains; they carry forward (not counted as savings here) and require an on-time ITR filing.

## 6. Review Before Execution

Every item above is a **candidate action** with an **estimated tax impact** - review before execution. This tool does not execute trades, does not file returns, and is not a substitute for professional advice. Before acting on any scenario: (1) have a **Chartered Accountant** verify the computation and edge cases (grandfathering, corporate actions, regime interplay, surcharge and cess, filing positions); (2) review the portfolio impact - allocation, liquidity, risk - with a **SEBI-registered investment adviser**; (3) re-check the figures against official records (AIS/TIS, Form 26AS, broker contract notes, CAS). This report is not investment advice, not tax advice, and not a recommendation to transact.
