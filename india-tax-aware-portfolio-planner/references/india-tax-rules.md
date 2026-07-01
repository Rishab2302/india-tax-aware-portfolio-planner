# India Capital-Gains Tax Rules (FY-Versioned)

**This file is the human-readable statement of the rules encoded in
`scripts/compute_capital_gains.py` (`FY_RULES` registry).** The registry is the
single source of truth the engine executes; this document explains it, cites
the official sources, and lists the caveats a Chartered Accountant (CA) must
verify. To add or adjust a financial year, change `FY_RULES` in one place and
update this file — see `CONTRIBUTING.md`.

Scope: resident Indian **salaried** individuals; **Indian listed equity shares
and equity-oriented mutual funds** where Securities Transaction Tax (STT)
conditions apply. Everything else (F&O, crypto, real estate, RSUs, foreign
shares, HUF/NRI/business income, debt funds) is out of scope for this MVP.

---

## FY 2025-26 (Assessment Year 2026-27)

*Baseline encoded per the project master plan; consistent with the Finance
(No. 2) Act, 2024 rates for transfers on or after 23 July 2024, and
cross-checked against secondary tax references as of 1 July 2026 with no
discrepancies found. The official Income Tax Department pages linked below are
the authoritative sources — re-verify against them when adding or auditing a
financial year. Every transfer inside FY 2025-26 is on or after 23 July 2024
by definition.*

| Rule | Encoded treatment |
|---|---|
| **Section 111A — STCG** on listed equity / equity-oriented funds (STT paid) | **20%** for transfers on or after 23 July 2024 |
| **Section 112A — LTCG** on listed equity / equity-oriented funds (STT paid) | **12.5% on gains above INR 1,25,000** for transfers on or after 23 July 2024 |
| **Holding period** | Long-term only if held **more than 12 months** |
| **Loss set-off** | Short-term capital loss (STCL) can be set off against **both STCG and LTCG**. Long-term capital loss (LTCL) can be set off **only against LTCG**. |
| **Carryforward** | Unadjusted capital losses can generally be carried forward for **eight assessment years**, provided the return for the loss year was filed on time. |
| **Costs modeled** | Brokerage, STT, stamp duty, exchange charges, DP charges, GST where applicable, and mutual-fund **exit loads** when known. |

### Set-off ordering implemented by the engine

1. Current-year STCL against current-year STCG.
2. Current-year LTCL against current-year LTCG (LTCL can never touch STCG).
3. Remaining current-year STCL against remaining LTCG. (LTCL is consumed
   against LTCG first because STCL is the more flexible loss — this ordering
   choice is taxpayer-favorable and not prescribed by statute; a CA may
   prefer a different allocation.)
4. Brought-forward losses, **oldest assessment year first** (minimizes expiry
   waste), applied after current-year losses: b/f STCL against remaining STCG
   then LTCG; b/f LTCL against remaining LTCG only.
5. The Section 112A exemption (INR 1,25,000) applies to **net LTCG after all
   set-off**, then tax is computed.

### How costs enter the numbers (CA-verify item)

All of the cost categories listed above are modeled, but they enter the
calculation in two different ways:

- **Deducted from the statutory gain** (as expenses of transfer/acquisition
  when supplied with realized sales): brokerage, stamp duty, exchange
  charges, DP charges, and GST on those charges.
- **Counted as transaction costs against a scenario's net benefit, but NOT
  deducted from the taxable gain:** STT (not deductible for Section 111A/112A
  income) and mutual-fund exit loads.

A CA should verify the deductibility of specific expense items for your
filing position.

---

## Official sources (encoded references)

- Section 111A — https://www.incometaxindia.gov.in/w/section-111a
- Section 112A — https://www.incometaxindia.gov.in/w/section-112a-59
- Treatment of income from different sources — https://www.incometaxindia.gov.in/w/treatment-of-income-from-different-sources-1
- Annual Information Statement — https://www.incometaxindia.gov.in/annual-information-statement
- View Form 26AS — https://www.incometaxindia.gov.in/view-your-tax-credit
- Set off and carry forward of losses — https://www.incometaxindia.gov.in/w/set-off-and-carry-forward-of-losses-under-the-income-tax-law
- SEBI investment advisers (investor guidance) — https://investor.sebi.gov.in/investment_advisor.html

---

## Caveats — a Chartered Accountant must verify edge cases

The engine deliberately does **not** model the following. Any of them can
change the outcome materially:

- **Grandfathering** of equity acquired on or before 31 January 2018
  (Section 112A fair-market-value substitution).
- **Corporate actions**: splits, bonuses, mergers, demergers, buybacks,
  rights issues — these change cost basis and holding periods.
- **Debt funds and mixed/hybrid asset classifications** (specified mutual
  funds, gold/silver funds, international feeder funds) — different rates and
  holding-period rules apply; the normalizer excludes them.
- **Surcharge and the 4% health & education cess** — not included in modeled
  figures.
- **Rebate (Section 87A) and regime interactions** — Section 111A/112A rates
  are the same under both regimes, but rebate/slab/surcharge interplay is not
  simulated.
- **On-time filing requirement** for loss carryforward (the engine assumes
  returns were filed on time when told losses exist).
- **STT condition applicability** for off-market transfers, gifts, ESOP
  acquisitions, and similar situations.

## Adding a new financial year

1. Add one entry to `FY_RULES` in `scripts/compute_capital_gains.py`.
2. Add a dated section to this file with the rates, thresholds and sources.
3. Add at least one test fixture for the new FY in `tests/`.
4. Update the supported-years list in the repo README and `CHANGELOG.md`.
