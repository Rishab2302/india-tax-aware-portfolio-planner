#!/usr/bin/env python3
"""Deterministic capital-gains engine for Indian listed equity and equity-oriented
mutual funds, versioned by financial year.

Scope (MVP): resident salaried individuals; Section 111A (STCG) and Section 112A
(LTCG) treatment for STT-paid listed equity shares and equity-oriented mutual
funds. Loss set-off (STCL against STCG and LTCG; LTCL against LTCG only) and
carryforward tracking across eight assessment years.

ALL rates and thresholds come from the FY_RULES registry below - never from
inline constants - so a new financial year can be added in exactly one place.
See references/india-tax-rules.md for the encoded rules, official source URLs
and the caveats a Chartered Accountant should verify.

Cost treatment (documented in references/india-tax-rules.md):
- `transfer_expenses` (brokerage, stamp duty, exchange charges, DP charges, GST
  on those charges) are deducted when computing the statutory gain.
- `stt` (Securities Transaction Tax) is tracked and reported but NOT deducted
  from the gain: STT is not a deductible expense for Section 111A/112A income.
- `exit_load` on mutual funds is likewise a transaction cost, not a deduction;
  the scenario simulator counts it against the net benefit of acting.

CLI:
    python compute_capital_gains.py --gains sample-capital-gains.csv --fy 2025-26
Prints a JSON assessment to stdout.

Standard library only.
"""
from __future__ import annotations

import argparse
import calendar
import csv
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ENGINE_VERSION = "0.1.0"

# --- FY-versioned rules registry -------------------------------------------------
# THE single source of truth for rates and thresholds. To support a new
# financial year, add one entry here and document it in
# references/india-tax-rules.md (see CONTRIBUTING.md for the checklist).
#
# FY 2025-26 sources (Income Tax Department of India):
#   Section 111A:  https://www.incometaxindia.gov.in/w/section-111a
#   Section 112A:  https://www.incometaxindia.gov.in/w/section-112a-59
#   Set-off/carryforward: https://www.incometaxindia.gov.in/w/set-off-and-carry-forward-of-losses-under-the-income-tax-law
FY_RULES = {
    "2025-26": {
        "assessment_year": "2026-27",
        "fy_start": date(2025, 4, 1),
        "fy_end": date(2026, 3, 31),
        # Transfers on or after 23 July 2024 (Finance (No. 2) Act, 2024 rates).
        # Every transfer inside FY 2025-26 is on/after that date by definition.
        "stcg_111a_rate": 0.20,
        "ltcg_112a_rate": 0.125,
        "ltcg_112a_exemption": 125000.0,
        "long_term_months": 12,          # long-term if held MORE than 12 months
        "carryforward_assessment_years": 8,
        "rate_note": ("Section 111A at 20% and Section 112A at 12.5% above INR "
                      "1,25,000 apply to transfers on or after 23 July 2024."),
    },
}


class UnsupportedFinancialYearError(ValueError):
    """Raised when the requested FY has no entry in FY_RULES."""


def get_fy_rules(fy: str) -> dict:
    try:
        return FY_RULES[fy]
    except KeyError:
        supported = ", ".join(sorted(FY_RULES))
        raise UnsupportedFinancialYearError(
            f"Financial year {fy!r} is not supported yet. Supported: {supported}. "
            f"See CONTRIBUTING.md to add a new FY to the rules registry."
        ) from None


def fy_to_ay(fy: str) -> str:
    """FY '2025-26' is assessed in AY '2026-27'."""
    start = int(fy[:4]) + 1
    return f"{start}-{(start + 1) % 100:02d}"


def add_months(d: date, months: int) -> date:
    """Calendar-aware month addition with day clamping (2024-02-29 + 12 -> 2025-02-28)."""
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def classify_holding_term(purchase_date: date, sale_date: date,
                          long_term_months: int = 12) -> str:
    """'long' only if held MORE than `long_term_months` months (statutory test)."""
    if sale_date <= purchase_date:
        raise ValueError(f"sale date {sale_date} is not after purchase date {purchase_date}")
    return "long" if sale_date > add_months(purchase_date, long_term_months) else "short"


# --- Data model -------------------------------------------------------------------

SUPPORTED_ASSET_TYPES = ("equity", "equity_mf")


@dataclass
class SaleRecord:
    """One realized (or hypothetical) sale of a single tax lot."""
    instrument_id: str
    asset_type: str            # 'equity' or 'equity_mf'
    units: float
    purchase_date: date
    sale_date: date
    cost_per_unit: float
    sale_price_per_unit: float
    transfer_expenses: float = 0.0   # brokerage/stamp/exchange/DP/GST - deductible
    stt: float = 0.0                 # reported, never deducted
    exit_load: float = 0.0           # reported, never deducted


@dataclass
class RealizedGain:
    instrument_id: str
    asset_type: str
    term: str                  # 'short' or 'long'
    units: float
    gain: float                # net of transfer_expenses; STT/exit load excluded
    proceeds: float
    cost_total: float
    transfer_expenses: float
    stt: float
    exit_load: float
    purchase_date: date
    sale_date: date


@dataclass
class CarriedForwardLoss:
    origin_ay: str             # assessment year the loss belongs to, e.g. '2024-25'
    loss_type: str             # 'STCL' or 'LTCL'
    amount: float


@dataclass
class AssessmentResult:
    fy: str
    ay: str
    realized: list
    stcg_total: float
    stcl_total: float
    ltcg_total: float
    ltcl_total: float
    net_stcg: float
    net_ltcg: float
    setoff_ledger: list
    exemption_used: float
    taxable_stcg: float
    taxable_ltcg: float
    stcg_tax: float
    ltcg_tax: float
    total_tax: float
    remaining_carryforward: list = field(default_factory=list)
    expired_carryforward: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    stt_paid_total: float = 0.0
    transfer_expenses_total: float = 0.0


# --- Carryforward helpers ----------------------------------------------------------

def carryforward_last_usable_ay(origin_ay: str, rules: dict) -> str:
    """A loss of AY X may be set off in the following N assessment years (N=8)."""
    last_start = int(origin_ay[:4]) + rules["carryforward_assessment_years"]
    return f"{last_start}-{(last_start + 1) % 100:02d}"


def is_carryforward_usable(origin_ay: str, current_ay: str, rules: dict) -> bool:
    origin_start = int(origin_ay[:4])
    current_start = int(current_ay[:4])
    last_start = origin_start + rules["carryforward_assessment_years"]
    return origin_start <= current_start <= last_start


_AY_FORMAT_RE = re.compile(r"^\d{4}-\d{2}$")


def carryforward_input_error(cf: "CarriedForwardLoss", current_ay: str):
    """Validate a brought-forward record; return an error message or None.

    A carried-forward loss must originate in an assessment year STRICTLY before
    the current one — a same-AY loss is a current-year loss (enter it as a
    sale), and a future AY is a data-entry error that would otherwise be
    silently mislabelled as expired or, worse, applied as a set-off.
    """
    if cf.loss_type not in ("STCL", "LTCL"):
        return f"unknown carried-forward loss type {cf.loss_type!r} (expected STCL or LTCL)"
    if not _AY_FORMAT_RE.match(str(cf.origin_ay or "")):
        return (f"carried-forward {cf.loss_type} has malformed origin AY "
                f"{cf.origin_ay!r} (expected YYYY-YY, e.g. 2024-25)")
    if int(cf.origin_ay[:4]) >= int(current_ay[:4]):
        return (f"carried-forward {cf.loss_type} of INR {cf.amount:,.2f} has origin AY "
                f"{cf.origin_ay}, which is not earlier than the assessment year "
                f"{current_ay} - a brought-forward loss must originate in a "
                f"previous AY")
    return None


# --- Gain computation ----------------------------------------------------------------

def compute_sale_gain(rec: SaleRecord, fy: str) -> RealizedGain:
    rules = get_fy_rules(fy)
    if rec.asset_type not in SUPPORTED_ASSET_TYPES:
        raise ValueError(
            f"asset type {rec.asset_type!r} for {rec.instrument_id} is out of scope "
            f"for this MVP (supported: {', '.join(SUPPORTED_ASSET_TYPES)})")
    if not (rules["fy_start"] <= rec.sale_date <= rules["fy_end"]):
        raise ValueError(
            f"sale of {rec.instrument_id} on {rec.sale_date} falls outside FY {fy} "
            f"({rules['fy_start']} to {rules['fy_end']})")
    if rec.purchase_date is None or rec.cost_per_unit is None:
        raise ValueError(
            f"sale of {rec.instrument_id} is missing purchase date or cost basis; "
            f"the engine cannot classify or compute it")
    term = classify_holding_term(rec.purchase_date, rec.sale_date,
                                 rules["long_term_months"])
    proceeds = rec.sale_price_per_unit * rec.units
    cost_total = rec.cost_per_unit * rec.units
    gain = proceeds - cost_total - rec.transfer_expenses
    return RealizedGain(
        instrument_id=rec.instrument_id, asset_type=rec.asset_type, term=term,
        units=rec.units, gain=gain, proceeds=proceeds, cost_total=cost_total,
        transfer_expenses=rec.transfer_expenses, stt=rec.stt,
        exit_load=rec.exit_load, purchase_date=rec.purchase_date,
        sale_date=rec.sale_date,
    )


# --- Set-off and tax -------------------------------------------------------------------

def run_assessment(sales: list, carried_forward: list, fy: str) -> AssessmentResult:
    """Full FY assessment: classify, set off losses, apply 112A exemption, tax.

    Set-off ordering (documented in references/india-tax-rules.md):
      1. Current-year STCL against current-year STCG.
      2. Current-year LTCL against current-year LTCG (LTCL can never touch STCG).
      3. Remaining current-year STCL against remaining LTCG (STCL is the more
         flexible loss, so LTCL is consumed against LTCG first).
      4. Brought-forward losses, oldest assessment year first: b/f STCL against
         remaining STCG then LTCG; b/f LTCL against remaining LTCG only.
      5. Section 112A exemption on net LTCG AFTER all set-off, then tax.
    """
    rules = get_fy_rules(fy)
    ay = rules["assessment_year"]
    warnings: list = []
    ledger: list = []

    for cf in carried_forward:
        err = carryforward_input_error(cf, ay)
        if err:
            raise ValueError(err)

    realized = [compute_sale_gain(s, fy) for s in sales]

    stcg = sum(g.gain for g in realized if g.term == "short" and g.gain > 0)
    stcl = -sum(g.gain for g in realized if g.term == "short" and g.gain < 0)
    ltcg = sum(g.gain for g in realized if g.term == "long" and g.gain > 0)
    ltcl = -sum(g.gain for g in realized if g.term == "long" and g.gain < 0)

    stcg_rem, ltcg_rem = stcg, ltcg

    # 1. Current-year STCL vs STCG
    use = min(stcl, stcg_rem)
    if use > 0:
        ledger.append({"step": "current_stcl_vs_stcg", "amount": round(use, 2)})
    stcg_rem -= use
    stcl_rem = stcl - use

    # 2. Current-year LTCL vs LTCG
    use = min(ltcl, ltcg_rem)
    if use > 0:
        ledger.append({"step": "current_ltcl_vs_ltcg", "amount": round(use, 2)})
    ltcg_rem -= use
    ltcl_rem = ltcl - use

    # 3. Remaining current-year STCL vs LTCG
    use = min(stcl_rem, ltcg_rem)
    if use > 0:
        ledger.append({"step": "current_stcl_vs_ltcg", "amount": round(use, 2)})
    ltcg_rem -= use
    stcl_rem -= use

    # 4. Brought-forward losses - oldest first (FIFO minimizes expiry waste)
    remaining_cf: list = []
    expired_cf: list = []
    for cf in sorted(carried_forward, key=lambda c: c.origin_ay):
        if not is_carryforward_usable(cf.origin_ay, ay, rules):
            expired_cf.append(cf)
            warnings.append(
                f"Carried-forward {cf.loss_type} of INR {cf.amount:,.2f} from AY "
                f"{cf.origin_ay} expired (last usable AY "
                f"{carryforward_last_usable_ay(cf.origin_ay, rules)}) and was not applied.")
            continue
        amount_left = cf.amount
        if cf.loss_type == "STCL":
            use = min(amount_left, stcg_rem)
            if use > 0:
                ledger.append({"step": "bf_stcl_vs_stcg", "amount": round(use, 2),
                               "source_origin_ay": cf.origin_ay})
                stcg_rem -= use
                amount_left -= use
            use = min(amount_left, ltcg_rem)
            if use > 0:
                ledger.append({"step": "bf_stcl_vs_ltcg", "amount": round(use, 2),
                               "source_origin_ay": cf.origin_ay})
                ltcg_rem -= use
                amount_left -= use
        else:  # LTCL - only against LTCG
            use = min(amount_left, ltcg_rem)
            if use > 0:
                ledger.append({"step": "bf_ltcl_vs_ltcg", "amount": round(use, 2),
                               "source_origin_ay": cf.origin_ay})
                ltcg_rem -= use
                amount_left -= use
        if amount_left > 0.005:
            remaining_cf.append(CarriedForwardLoss(cf.origin_ay, cf.loss_type,
                                                   round(amount_left, 2)))
            last = carryforward_last_usable_ay(cf.origin_ay, rules)
            if last == ay:
                warnings.append(
                    f"Carried-forward {cf.loss_type} of INR {amount_left:,.2f} from AY "
                    f"{cf.origin_ay} will EXPIRE after AY {ay} if unused.")

    # Unabsorbed current-year losses become fresh carryforward tagged to this AY.
    if stcl_rem > 0.005:
        remaining_cf.append(CarriedForwardLoss(ay, "STCL", round(stcl_rem, 2)))
    if ltcl_rem > 0.005:
        remaining_cf.append(CarriedForwardLoss(ay, "LTCL", round(ltcl_rem, 2)))

    # 5. Exemption and tax
    net_stcg, net_ltcg = stcg_rem, ltcg_rem
    exemption_used = min(rules["ltcg_112a_exemption"], net_ltcg)
    taxable_ltcg = max(0.0, net_ltcg - exemption_used)
    taxable_stcg = net_stcg
    stcg_tax = taxable_stcg * rules["stcg_111a_rate"]
    ltcg_tax = taxable_ltcg * rules["ltcg_112a_rate"]

    return AssessmentResult(
        fy=fy, ay=ay, realized=realized,
        stcg_total=round(stcg, 2), stcl_total=round(stcl, 2),
        ltcg_total=round(ltcg, 2), ltcl_total=round(ltcl, 2),
        net_stcg=round(net_stcg, 2), net_ltcg=round(net_ltcg, 2),
        setoff_ledger=ledger,
        exemption_used=round(exemption_used, 2),
        taxable_stcg=round(taxable_stcg, 2), taxable_ltcg=round(taxable_ltcg, 2),
        stcg_tax=round(stcg_tax, 2), ltcg_tax=round(ltcg_tax, 2),
        total_tax=round(stcg_tax + ltcg_tax, 2),
        remaining_carryforward=remaining_cf, expired_carryforward=expired_cf,
        warnings=warnings,
        stt_paid_total=round(sum(g.stt for g in realized), 2),
        transfer_expenses_total=round(sum(g.transfer_expenses for g in realized), 2),
    )


# --- CSV loading (sample-capital-gains.csv format) -----------------------------------

def _parse_date_iso(value: str, context: str) -> date:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        raise ValueError(f"{context}: expected ISO date (YYYY-MM-DD), got {value!r}")


def _to_float(value, default=0.0) -> float:
    if value is None or str(value).strip() == "":
        return default
    return float(str(value).replace(",", "").strip())


def load_gains_csv(path) -> tuple:
    """Load realized sales and carried-forward losses from the documented CSV format.

    Columns (see references/data-requirements.md):
      record_type: 'realized' or 'carryforward'
      realized rows: instrument_id, asset_type, units, purchase_date, sale_date,
                     cost_per_unit, sale_price_per_unit, transfer_expenses, stt, exit_load
      carryforward rows: loss_type (STCL/LTCL), origin_ay, amount
    """
    sales, carried = [], []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for i, row in enumerate(csv.DictReader(fh), start=2):
            kind = (row.get("record_type") or "").strip().lower()
            if kind == "realized":
                sales.append(SaleRecord(
                    instrument_id=row["instrument_id"].strip(),
                    asset_type=row["asset_type"].strip(),
                    units=_to_float(row["units"]),
                    purchase_date=_parse_date_iso(row["purchase_date"], f"row {i}"),
                    sale_date=_parse_date_iso(row["sale_date"], f"row {i}"),
                    cost_per_unit=_to_float(row["cost_per_unit"]),
                    sale_price_per_unit=_to_float(row["sale_price_per_unit"]),
                    transfer_expenses=_to_float(row.get("transfer_expenses")),
                    stt=_to_float(row.get("stt")),
                    exit_load=_to_float(row.get("exit_load")),
                ))
            elif kind == "carryforward":
                carried.append(CarriedForwardLoss(
                    origin_ay=row["origin_ay"].strip(),
                    loss_type=row["loss_type"].strip().upper(),
                    amount=_to_float(row["amount"]),
                ))
            elif kind:
                raise ValueError(f"row {i}: unknown record_type {kind!r}")
    return sales, carried


def assessment_to_dict(result: AssessmentResult, rules: dict) -> dict:
    return {
        "engine_version": ENGINE_VERSION,
        "fy": result.fy,
        "ay": result.ay,
        "stcg_total": result.stcg_total,
        "stcl_total": result.stcl_total,
        "ltcg_total": result.ltcg_total,
        "ltcl_total": result.ltcl_total,
        "net_stcg": result.net_stcg,
        "net_ltcg": result.net_ltcg,
        "setoff_ledger": result.setoff_ledger,
        "exemption_used": result.exemption_used,
        "taxable_stcg": result.taxable_stcg,
        "taxable_ltcg": result.taxable_ltcg,
        "stcg_tax": result.stcg_tax,
        "ltcg_tax": result.ltcg_tax,
        "total_tax": result.total_tax,
        "stt_paid_total": result.stt_paid_total,
        "transfer_expenses_total": result.transfer_expenses_total,
        "remaining_carryforward": [
            {"loss_type": c.loss_type, "origin_ay": c.origin_ay, "amount": c.amount,
             "last_usable_ay": carryforward_last_usable_ay(c.origin_ay, rules)}
            for c in result.remaining_carryforward],
        "expired_carryforward": [
            {"loss_type": c.loss_type, "origin_ay": c.origin_ay, "amount": c.amount}
            for c in result.expired_carryforward],
        "warnings": result.warnings,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Compute Section 111A/112A capital gains, loss set-off and "
                    "carryforward for one financial year. Prints JSON to stdout.")
    parser.add_argument("--gains", required=True,
                        help="CSV of realized sales + carried-forward losses "
                             "(see assets/sample-capital-gains.csv)")
    parser.add_argument("--fy", required=True,
                        help="Financial year, e.g. 2025-26")
    args = parser.parse_args(argv)

    try:
        rules = get_fy_rules(args.fy)
        sales, carried = load_gains_csv(Path(args.gains))
        result = run_assessment(sales, carried, args.fy)
    except (UnsupportedFinancialYearError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    json.dump(assessment_to_dict(result, rules), sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
