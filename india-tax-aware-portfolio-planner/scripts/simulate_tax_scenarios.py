#!/usr/bin/env python3
"""Rank tax-aware sale/rebalance scenarios and emit a CA/RIA review-ready report.

Scenarios evaluated (all as CANDIDATE actions, never trade commands):
  1. harvest_losses            - realize unrealized losses to offset gains
  2. book_ltcg_112a            - realize long-term gains within the 112A exemption
  3. use_carried_forward_losses - quantify prior-year loss set-off
  4. do_nothing                - the explicit null action, always present

Every scenario's tax impact is computed by DIFFING two runs of the
deterministic engine (compute_capital_gains.run_assessment): baseline vs
baseline+hypothetical sales. The simulator therefore can never disagree with
the statutory engine about rates, set-off ordering or the 112A exemption.

Confidence model: high / medium / low. Missing cost basis or purchase dates,
average-cost assumptions, unknown exit loads and an absent income profile each
degrade confidence and add explicit warnings - the tool NEVER emits a
high-confidence recommendation when key data is missing (see SKILL.md).

CLI:
    python simulate_tax_scenarios.py --holdings normalized_holdings.csv \
        --gains sample-capital-gains.csv --fy 2025-26 --as-of 2026-03-15 \
        [--regime old|new] [--salary-income N] [--deductions N] \
        [--normalization-report normalization_report.json] [--out report.md]

Standard library only.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import compute_capital_gains as ccg
import normalize_holdings as nh

# Transaction-cost assumptions (overridable via run_simulation(cost_model=...)).
# Percentages are decimal fractions of trade value. Documented in the report's
# Assumptions section so a CA can adjust them.
DEFAULT_COST_MODEL = {
    "equity_brokerage_pct": 0.0010,      # discount-broker delivery assumption
    "gst_on_brokerage_pct": 0.18,
    "equity_stt_delivery_pct": 0.0010,   # STT on delivery buy AND sell
    "equity_exchange_txn_pct": 0.0000345,
    "equity_stamp_buy_pct": 0.00015,
    "mf_stt_redemption_pct": 0.00001,    # equity-oriented MF redemption STT
    "mf_stamp_buy_pct": 0.00005,
    # Conservative: assume sold positions are repurchased to preserve the
    # portfolio, so round-trip frictions count against every scenario.
    "assume_repurchase": True,
}

_CONF_LEVEL = {"high": 2, "medium": 1, "low": 0}


def _min_confidence(*levels: str) -> str:
    return min(levels, key=lambda c: _CONF_LEVEL[c])


def _fmt(x) -> str:
    if isinstance(x, float):
        return f"{x:,.2f}"
    return str(x)


@dataclass
class Scenario:
    name: str
    title: str
    candidate_actions: list
    est_tax_saved: float
    est_costs: float
    net_benefit: float
    confidence: str
    warnings: list = field(default_factory=list)
    risks: list = field(default_factory=list)
    details: dict = field(default_factory=dict)


@dataclass
class SimulationResult:
    fy: str
    ay: str
    as_of: date
    scenarios: list
    baseline: object                 # ccg.AssessmentResult
    confidence: str
    warnings: list
    lots: list = field(default_factory=list)
    profile: dict = None
    exclusions: list = field(default_factory=list)
    engine_version: str = ccg.ENGINE_VERSION


# --- Lot helpers -------------------------------------------------------------------

def _lot_usable(lot) -> bool:
    return (lot.cost_per_unit is not None
            and lot.purchase_date is not None
            and lot.current_price_per_unit is not None)


def _unrealized_pnl(lot) -> float:
    return (lot.current_price_per_unit - lot.cost_per_unit) * lot.units


def _lot_term(lot, as_of: date, rules: dict) -> str:
    if lot.purchase_date is None or lot.purchase_date >= as_of:
        return "unknown"
    return ccg.classify_holding_term(lot.purchase_date, as_of,
                                     rules["long_term_months"])


def _hyp_sale(lot, as_of: date) -> ccg.SaleRecord:
    """A hypothetical whole-lot sale at the current price on the as-of date.

    Transaction frictions are accounted in est_costs (not as deductible
    transfer_expenses) to avoid double counting; this slightly understates the
    deductible-expense benefit, which is the conservative direction.
    """
    return ccg.SaleRecord(
        instrument_id=lot.instrument_id, asset_type=lot.asset_type,
        units=lot.units, purchase_date=lot.purchase_date, sale_date=as_of,
        cost_per_unit=lot.cost_per_unit,
        sale_price_per_unit=lot.current_price_per_unit,
    )


def estimate_sale_costs(lot, as_of: date, cost_model: dict) -> dict:
    """Estimated frictions for selling (and optionally repurchasing) one lot."""
    value = (lot.current_price_per_unit or 0.0) * lot.units
    cm = cost_model
    if lot.asset_type == "equity_mf":
        sell = value * cm["mf_stt_redemption_pct"]
        rebuy = value * cm["mf_stamp_buy_pct"]
    else:
        brokerage = value * cm["equity_brokerage_pct"]
        gst = brokerage * cm["gst_on_brokerage_pct"]
        sell = brokerage + gst + value * (cm["equity_stt_delivery_pct"]
                                          + cm["equity_exchange_txn_pct"])
        rebuy = brokerage + gst + value * (cm["equity_stt_delivery_pct"]
                                           + cm["equity_exchange_txn_pct"]
                                           + cm["equity_stamp_buy_pct"])
    exit_load = 0.0
    if (lot.asset_type == "equity_mf" and lot.exit_load_pct
            and lot.purchase_date is not None):
        min_days = lot.exit_load_min_days if lot.exit_load_min_days else 365
        if (as_of - lot.purchase_date).days < min_days:
            exit_load = value * lot.exit_load_pct
    repurchase = rebuy if cm.get("assume_repurchase", True) else 0.0
    return {
        "sell_costs": round(sell, 2),
        "repurchase_costs": round(repurchase, 2),
        "exit_load": round(exit_load, 2),
        "total": round(sell + repurchase + exit_load, 2),
    }


# --- Data quality / confidence -----------------------------------------------------

def assess_data_quality(lots, profile) -> tuple:
    """Return (confidence, warnings). Severity: high issues -> 'low',
    medium issues -> 'medium', else 'high'."""
    high, medium = [], []
    for lot in lots:
        if lot.cost_per_unit is None:
            high.append(f"{lot.instrument_id}: cost basis missing - the lot was "
                        f"excluded from scenario savings.")
        elif lot.cost_basis_quality == "average_cost_assumed":
            medium.append(f"{lot.instrument_id}: average-cost basis assumed - "
                          f"lot-level gains may differ. Provide the transaction "
                          f"ledger for exact tax lots.")
        if lot.purchase_date is None:
            high.append(f"{lot.instrument_id}: purchase date missing - holding "
                        f"period (STCG/LTCG) cannot be classified.")
        if lot.asset_type == "equity_mf" and lot.exit_load_pct is None:
            medium.append(f"{lot.instrument_id}: exit load unknown - redemption "
                          f"costs may be understated.")
    if not profile or not profile.get("regime"):
        medium.append("Income/regime profile not provided - slab income, rebate "
                      "and surcharge interactions are not modeled.")
    if high:
        return "low", high + medium
    if medium:
        return "medium", high + medium
    return "high", []


# --- Scenario builders ---------------------------------------------------------------

def _scenario_harvest(lots, valid_sales, carried_forward, fy, as_of, cost_model,
                      baseline, base_confidence, sim_warnings):
    rules = ccg.get_fy_rules(fy)
    candidates = [l for l in lots if _lot_usable(l) and _unrealized_pnl(l) < 0]
    # A lot purchased on/after the as-of date cannot be modeled as sold on it
    # (the engine rightly rejects sale_date <= purchase_date) — skip with a
    # warning instead of letting one lot abort the whole simulation.
    loss_lots = [l for l in candidates if l.purchase_date < as_of]
    for skipped in candidates:
        if skipped.purchase_date >= as_of:
            sim_warnings.append(
                f"{skipped.instrument_id}: lot purchased "
                f"{skipped.purchase_date.isoformat()} is on/after the as-of date "
                f"{as_of.isoformat()} and was left out of the harvest scenario.")
    if not loss_lots:
        return None
    loss_lots.sort(key=_unrealized_pnl)  # biggest loss first

    hyp = [_hyp_sale(l, as_of) for l in loss_lots]
    with_result = ccg.run_assessment(valid_sales + hyp, carried_forward, fy)
    tax_saved = round(max(0.0, baseline.total_tax - with_result.total_tax), 2)

    costs = [estimate_sale_costs(l, as_of, cost_model) for l in loss_lots]
    est_costs = round(sum(c["total"] for c in costs), 2)
    exit_loads = round(sum(c["exit_load"] for c in costs), 2)

    fresh_cf = lambda r: sum(c.amount for c in r.remaining_carryforward
                             if c.origin_ay == r.ay)
    cf_created = round(fresh_cf(with_result) - fresh_cf(baseline), 2)

    warnings = []
    if exit_loads > 0:
        warnings.append(f"Exit load of INR {exit_loads:,.2f} applies to one or "
                        f"more mutual-fund lots and reduces the net benefit.")
    if cf_created > 0:
        warnings.append(f"INR {cf_created:,.2f} of harvested losses exceed this "
                        f"FY's gains; they carry forward (not counted as savings "
                        f"here) and require an on-time ITR filing.")

    confidence = base_confidence
    if any(l.asset_type == "equity_mf" and l.exit_load_pct is None
           for l in loss_lots):
        confidence = _min_confidence(confidence, "medium")

    actions = [
        (f"Candidate action: realising the unrealised loss of INR "
         f"{abs(_unrealized_pnl(l)):,.0f} on {l.units:g} units of "
         f"{l.instrument_id} before FY end - review before execution.")
        for l in loss_lots]

    return Scenario(
        name="harvest_losses",
        title="Harvest losses to offset gains",
        candidate_actions=actions,
        est_tax_saved=tax_saved, est_costs=est_costs,
        net_benefit=round(tax_saved - est_costs, 2),
        confidence=confidence, warnings=warnings,
        risks=[
            "Market movement between this report and execution changes the numbers.",
            "India has no formal wash-sale rule for listed equity, but repurchase "
            "timing and intent should be reviewed with a Chartered Accountant.",
            "Portfolio drift if the sold positions are not re-established.",
        ],
        details={
            "lots": [l.instrument_id for l in loss_lots],
            "loss_realised": round(sum(_unrealized_pnl(l) for l in loss_lots), 2),
            "baseline_tax": baseline.total_tax,
            "tax_after_scenario": with_result.total_tax,
            "additional_carryforward_created": cf_created,
        },
    )


def _scenario_book_ltcg(lots, valid_sales, carried_forward, fy, as_of, cost_model,
                        baseline, base_confidence):
    rules = ccg.get_fy_rules(fy)
    gain_lots = [l for l in lots
                 if _lot_usable(l) and _unrealized_pnl(l) > 0
                 and _lot_term(l, as_of, rules) == "long"]
    if not gain_lots:
        return None
    gain_lots.sort(key=_unrealized_pnl, reverse=True)

    # Greedy whole-lot selection, capped at the remaining 112A exemption
    # headroom. Loss set-off would keep marginal tax at zero far beyond the
    # threshold, but booking into loss capacity is NOT this scenario (that
    # play belongs to use_carried_forward_losses) — without the cap the
    # scenario would claim loss-funded step-up as new 112A savings.
    # (Whole lots are an MVP simplification, stated in the report assumptions.)
    headroom = round(rules["ltcg_112a_exemption"] - baseline.exemption_used, 2)
    if headroom <= 0:
        return None
    selection, booked_sum = [], 0.0
    for lot in gain_lots:
        pnl = _unrealized_pnl(lot)
        if booked_sum + pnl > headroom + 0.005:
            continue
        candidate = selection + [lot]
        hyp = [_hyp_sale(l, as_of) for l in candidate]
        tax_with = ccg.run_assessment(valid_sales + hyp, carried_forward, fy).total_tax
        if tax_with - baseline.total_tax <= 0.005:
            selection = candidate
            booked_sum += pnl
    if not selection:
        return None

    hyp = [_hyp_sale(l, as_of) for l in selection]
    with_result = ccg.run_assessment(valid_sales + hyp, carried_forward, fy)
    booked = round(sum(_unrealized_pnl(l) for l in selection), 2)
    additional_tax_now = round(with_result.total_tax - baseline.total_tax, 2)
    est_costs = round(sum(estimate_sale_costs(l, as_of, cost_model)["total"]
                          for l in selection), 2)
    # Benefit = future 112A tax avoided by stepping up the cost basis, assuming
    # repurchase at the current price. Only the exemption-funded portion counts:
    # gains absorbed by loss set-off carry no NEW saving (the losses already
    # had that offset value).
    exemption_delta = round(with_result.exemption_used - baseline.exemption_used, 2)
    losses_consumed = round(booked - exemption_delta, 2)
    est_tax_saved = round(exemption_delta * rules["ltcg_112a_rate"], 2)

    actions = [
        (f"Candidate action: booking the long-term gain of INR "
         f"{_unrealized_pnl(l):,.0f} on {l.units:g} units of {l.instrument_id} "
         f"within the Section 112A exemption - review before execution.")
        for l in selection]

    scenario_warnings = [
        "The estimated saving is FUTURE tax avoided via a stepped-up cost "
        "basis; it assumes repurchase at the current price and realization of "
        "the exemption headroom this FY."]
    if losses_consumed > 0.005:
        scenario_warnings.append(
            f"INR {losses_consumed:,.2f} of the booked gains are absorbed by "
            f"loss set-off; that portion carries no new saving here (the "
            f"losses already had offset value - see the "
            f"use_carried_forward_losses scenario).")

    return Scenario(
        name="book_ltcg_112a",
        title="Book LTCG within the Section 112A exemption",
        candidate_actions=actions,
        est_tax_saved=est_tax_saved, est_costs=est_costs,
        net_benefit=round(est_tax_saved - est_costs, 2),
        confidence=_min_confidence(base_confidence, "medium"),
        warnings=scenario_warnings,
        risks=[
            "Repurchase price may differ from the sale price (gap risk).",
            "The INR 1,25,000 exemption is shared with every other 112A sale "
            "this FY - later sales reduce the available headroom.",
            "Exemption headroom interacts with brought-forward losses; the "
            "engine set-off applies losses before the exemption.",
        ],
        details={
            "lots": [l.instrument_id for l in selection],
            "gains_booked": booked,
            "additional_tax_now": additional_tax_now,
            "threshold_available": headroom,
            "exemption_used_after": with_result.exemption_used,
            "absorbed_by_loss_setoff": losses_consumed,
        },
    )


def _scenario_use_cf(lots, valid_sales, carried_forward, fy, as_of,
                     baseline, base_confidence):
    if not carried_forward:
        return None
    rules = ccg.get_fy_rules(fy)
    without_cf_tax = ccg.run_assessment(valid_sales, [], fy).total_tax
    est_tax_saved = round(max(0.0, without_cf_tax - baseline.total_tax), 2)
    absorbed = round(sum(e["amount"] for e in baseline.setoff_ledger
                         if e.get("source_origin_ay")), 2)
    remaining_bf = round(sum(c.amount for c in baseline.remaining_carryforward
                             if c.origin_ay != baseline.ay), 2)

    warnings = []
    for c in baseline.remaining_carryforward:
        if (c.origin_ay != baseline.ay
                and ccg.carryforward_last_usable_ay(c.origin_ay, rules) == baseline.ay):
            warnings.append(f"{c.loss_type} of INR {c.amount:,.2f} from AY "
                            f"{c.origin_ay} expires after AY {baseline.ay} if unused.")

    actions = [
        (f"Candidate action: confirming Schedule CFL of the previous ITR matches "
         f"the carried-forward losses supplied, so the INR {absorbed:,.2f} "
         f"set-off is claimed in AY {baseline.ay}.")]
    unrealized_lt_gains = sum(
        _unrealized_pnl(l) for l in lots
        if _lot_usable(l) and _unrealized_pnl(l) > 0
        and _lot_term(l, as_of, rules) == "long")
    if remaining_bf > 0 and unrealized_lt_gains > 0:
        actions.append(
            f"Candidate action: realising additional eligible gains (up to INR "
            f"{remaining_bf:,.2f}) so remaining brought-forward losses are "
            f"absorbed before they expire - review before execution.")

    return Scenario(
        name="use_carried_forward_losses",
        title="Use carried-forward losses",
        candidate_actions=actions,
        est_tax_saved=est_tax_saved, est_costs=0.0,
        net_benefit=est_tax_saved,
        confidence=base_confidence, warnings=warnings,
        risks=["Set-off is only available if the loss-year return was filed on "
               "time; verify Schedule CFL with your Chartered Accountant."],
        details={
            "loss_absorbed": absorbed,
            "remaining_carryforward": remaining_bf,
            "tax_without_carryforward": without_cf_tax,
            "baseline_tax": baseline.total_tax,
        },
    )


def _scenario_do_nothing(baseline, others, base_confidence):
    best = max(others, key=lambda s: s.net_benefit, default=None)
    if best is None or best.net_benefit <= 0:
        reason = ("No candidate scenario beats its own transaction costs and "
                  "exit loads with the data provided - not acting is the "
                  "leading candidate.")
    else:
        reason = (f"Provided for comparison: the leading alternative "
                  f"('{best.title}') shows an estimated net benefit of INR "
                  f"{best.net_benefit:,.2f}.")
    return Scenario(
        name="do_nothing",
        title="Do nothing (baseline)",
        candidate_actions=[
            f"Candidate action: taking no portfolio action this FY; the current "
            f"estimated Section 111A/112A liability stays INR "
            f"{baseline.total_tax:,.2f}."],
        est_tax_saved=0.0, est_costs=0.0, net_benefit=0.0,
        confidence=base_confidence,
        risks=["Unused 112A exemption headroom and expiring carried-forward "
               "losses lapse if never acted on."],
        details={"baseline_tax": baseline.total_tax, "reason": reason},
    )


# --- Simulation entry point ------------------------------------------------------------

def run_simulation(lots, sales, carried_forward, fy, as_of,
                   profile=None, cost_model=None, exclusions=None) -> SimulationResult:
    rules = ccg.get_fy_rules(fy)
    cost_model = cost_model or DEFAULT_COST_MODEL
    warnings = []

    if not (rules["fy_start"] <= as_of <= rules["fy_end"]):
        clamped = min(max(as_of, rules["fy_start"]), rules["fy_end"])
        warnings.append(
            f"As-of date {as_of.isoformat()} is outside FY {fy} "
            f"({rules['fy_start']} to {rules['fy_end']}); scenario sales are "
            f"modeled at {clamped.isoformat()} instead.")
        as_of = clamped

    valid_sales = []
    for s in sales:
        if rules["fy_start"] <= s.sale_date <= rules["fy_end"]:
            valid_sales.append(s)
        else:
            warnings.append(f"Realized sale of {s.instrument_id} on "
                            f"{s.sale_date.isoformat()} falls outside FY {fy} "
                            f"and was excluded from this assessment.")

    # Degrade, don't crash: drop invalid brought-forward records with a warning
    # (the engine itself rejects them strictly).
    valid_cf = []
    for c in carried_forward:
        err = ccg.carryforward_input_error(c, rules["assessment_year"])
        if err:
            warnings.append(f"Ignored invalid carried-forward record: {err}.")
        else:
            valid_cf.append(c)
    carried_forward = valid_cf

    baseline = ccg.run_assessment(valid_sales, list(carried_forward), fy)
    warnings.extend(baseline.warnings)

    confidence, quality_warnings = assess_data_quality(lots, profile)
    warnings.extend(quality_warnings)

    scenarios = []
    for builder in (
        lambda: _scenario_harvest(lots, valid_sales, carried_forward, fy, as_of,
                                  cost_model, baseline, confidence, warnings),
        lambda: _scenario_book_ltcg(lots, valid_sales, carried_forward, fy, as_of,
                                    cost_model, baseline, confidence),
        lambda: _scenario_use_cf(lots, valid_sales, carried_forward, fy, as_of,
                                 baseline, confidence),
    ):
        scn = builder()
        if scn is not None:
            scenarios.append(scn)
    scenarios.append(_scenario_do_nothing(baseline, scenarios, confidence))
    scenarios.sort(key=lambda s: s.net_benefit, reverse=True)

    return SimulationResult(
        fy=fy, ay=baseline.ay, as_of=as_of, scenarios=scenarios,
        baseline=baseline, confidence=confidence, warnings=warnings,
        lots=list(lots), profile=profile, exclusions=list(exclusions or []),
    )


# --- Report (contract defined in references/output-format.md) ----------------------------

def build_report(sim: SimulationResult) -> str:
    rules = ccg.get_fy_rules(sim.fy)
    cm = DEFAULT_COST_MODEL
    lines = []
    add = lines.append

    add("# India Tax-Aware Portfolio Scenario Report")
    add("")
    add(f"**Financial year:** FY {sim.fy} (AY {sim.ay}) | "
        f"**As-of date:** {sim.as_of.isoformat()} | "
        f"**Engine:** v{sim.engine_version} (FY-versioned) | "
        f"**Overall confidence:** {sim.confidence}")
    add("")

    add("## 1. Assumptions")
    add("")
    regime = (sim.profile or {}).get("regime")
    if regime:
        regime_note = (f"Inputs indicate the **{regime} tax regime**. The Section "
                       f"111A/112A special rates modeled here are the same under "
                       f"both the old and new regimes; regime choice affects slab "
                       f"income, deductions, rebate and surcharge - compare "
                       f"regimes with your Chartered Accountant.")
    else:
        regime_note = ("No tax-regime information was provided. The Section "
                       "111A/112A special rates modeled here are the same under "
                       "both the old and new regimes; regime choice affects slab "
                       "income, deductions, rebate and surcharge - discuss the "
                       "comparison with your Chartered Accountant.")
    assumptions = [
        f"STCG (Section 111A): {rules['stcg_111a_rate']:.1%}; LTCG (Section "
        f"112A): {rules['ltcg_112a_rate']:.1%} above INR "
        f"{rules['ltcg_112a_exemption']:,.0f}. {rules['rate_note']}",
        "Long-term means held MORE than 12 months (listed equity and "
        "equity-oriented mutual funds).",
        "Loss set-off: current-year STCL against STCG then LTCG; LTCL against "
        "LTCG only; brought-forward losses applied oldest-first after "
        "current-year losses; the 112A exemption applies after all set-off.",
        "Surcharge and the 4% health & education cess are NOT included in the "
        "modeled figures.",
        "STT and mutual-fund exit loads are counted as transaction costs, not "
        "as deductions from the taxable gain; brokerage/stamp/exchange/DP "
        "charges reduce the statutory gain when supplied with realized sales.",
        f"Transaction-cost model (editable): equity brokerage "
        f"{cm['equity_brokerage_pct']:.3%} + 18% GST, STT "
        f"{cm['equity_stt_delivery_pct']:.3%} each side, round-trip repurchase "
        f"assumed = {cm['assume_repurchase']}.",
        "Scenario sales model whole lots only (no partial-lot sales).",
        regime_note,
    ]
    for a in assumptions:
        add(f"- {a}")
    add("")

    add("## 2. Input Summary (Redacted)")
    add("")
    add("Instrument-level data only; identity fields should have been removed "
        "with `redact_sensitive_fields.py` before any document left your machine.")
    add("")
    n_eq = sum(1 for l in sim.lots if l.asset_type == "equity")
    n_mf = sum(1 for l in sim.lots if l.asset_type == "equity_mf")
    add(f"- Holdings: {len(sim.lots)} tax lot(s) - {n_eq} listed equity, "
        f"{n_mf} equity mutual fund.")
    add(f"- Realized sales this FY: {len(sim.baseline.realized)} "
        f"(STCG {_fmt(sim.baseline.stcg_total)}, STCL {_fmt(sim.baseline.stcl_total)}, "
        f"LTCG {_fmt(sim.baseline.ltcg_total)}, LTCL {_fmt(sim.baseline.ltcl_total)} INR).")
    cf_in = [c for c in sim.baseline.remaining_carryforward
             if c.origin_ay != sim.baseline.ay]
    add(f"- Brought-forward losses remaining after set-off: "
        + (", ".join(f"{c.loss_type} INR {c.amount:,.2f} (AY {c.origin_ay})"
                     for c in cf_in) if cf_in else "none")
        + ".")
    add(f"- Baseline estimated liability: INR {sim.baseline.total_tax:,.2f} "
        f"(STCG tax {_fmt(sim.baseline.stcg_tax)}, LTCG tax "
        f"{_fmt(sim.baseline.ltcg_tax)}, 112A exemption used "
        f"{_fmt(sim.baseline.exemption_used)}).")
    if sim.profile:
        prof_bits = []
        if sim.profile.get("salary_income") is not None:
            prof_bits.append(f"salary income INR "
                             f"{sim.profile['salary_income']:,.0f} (context only)")
        if sim.profile.get("regime"):
            prof_bits.append(f"{sim.profile['regime']} regime")
        if sim.profile.get("deductions") is not None:
            prof_bits.append(f"deductions INR {sim.profile['deductions']:,.0f}")
        if prof_bits:
            add(f"- Profile: {', '.join(prof_bits)}.")
    if sim.lots:
        rules_l = rules
        add("")
        add("| Lot | Instrument | Type | Units | Purchase | Term (as-of) | "
            "Unrealised P&L (INR) |")
        add("|---|---|---|---|---|---|---|")
        for l in sim.lots:
            pnl = (_fmt(_unrealized_pnl(l)) if _lot_usable(l) else "unknown")
            add(f"| {l.lot_id} | {l.instrument_id} | {l.asset_type} | {l.units:g} "
                f"| {l.purchase_date.isoformat() if l.purchase_date else 'unknown'} "
                f"| {_lot_term(l, sim.as_of, rules_l)} | {pnl} |")
    if sim.exclusions:
        add("")
        add("**Out-of-scope holdings (excluded from analysis):**")
        add("")
        add("| Instrument | Reason |")
        add("|---|---|")
        for e in sim.exclusions:
            add(f"| {e.get('instrument', '?')} | {e.get('reason', '')} |")
    add("")

    add("## 3. Scenario Comparison")
    add("")
    add("| Rank | Scenario | Est. tax saved (INR) | Est. costs (INR) | "
        "Net benefit (INR) | Confidence |")
    add("|---|---|---|---|---|---|")
    for i, s in enumerate(sim.scenarios, start=1):
        add(f"| {i} | {s.title} | {_fmt(s.est_tax_saved)} | {_fmt(s.est_costs)} "
            f"| {_fmt(s.net_benefit)} | {s.confidence} |")
    add("")

    add("## 4. Scenario Details")
    add("")
    for s in sim.scenarios:
        add(f"### {s.title} (`{s.name}`) - confidence: {s.confidence}")
        add("")
        for a in s.candidate_actions:
            add(f"- {a}")
        add("")
        add(f"Estimated tax saved INR {_fmt(s.est_tax_saved)}; estimated costs "
            f"INR {_fmt(s.est_costs)}; net benefit INR {_fmt(s.net_benefit)}.")
        if s.details:
            add("")
            for k, v in s.details.items():
                add(f"- {k.replace('_', ' ')}: {_fmt(v)}")
        if s.risks:
            add("")
            add("Risks:")
            for r in s.risks:
                add(f"- {r}")
        if s.warnings:
            add("")
            add("Warnings:")
            for w in s.warnings:
                add(f"- {w}")
        add("")

    add("## 5. Missing Data & Warnings")
    add("")
    all_warnings = list(dict.fromkeys(
        sim.warnings + [w for s in sim.scenarios for w in s.warnings]))
    if all_warnings:
        for w in all_warnings:
            add(f"- {w}")
    else:
        add("- None identified from the supplied data.")
    add("")

    add("## 6. Review Before Execution")
    add("")
    add("Every item above is a **candidate action** with an **estimated tax "
        "impact** - review before execution. This tool does not execute trades, "
        "does not file returns, and is not a substitute for professional advice. "
        "Before acting on any scenario: (1) have a **Chartered Accountant** "
        "verify the computation and edge cases (grandfathering, corporate "
        "actions, regime interplay, surcharge and cess, filing positions); "
        "(2) review the portfolio impact - allocation, liquidity, risk - with a "
        "**SEBI-registered investment adviser**; (3) re-check the figures "
        "against official records (AIS/TIS, Form 26AS, broker contract notes, "
        "CAS). This report is not investment advice, not tax advice, and not a "
        "recommendation to transact.")
    add("")
    return "\n".join(lines)


# --- CLI -----------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Simulate and rank tax-aware portfolio scenarios; emit a "
                    "CA/SEBI-RIA review-ready markdown report.")
    parser.add_argument("--holdings", help="normalized_holdings.csv from "
                        "normalize_holdings.py")
    parser.add_argument("--gains", help="Realized gains + carryforward CSV "
                        "(see assets/sample-capital-gains.csv)")
    parser.add_argument("--fy", required=True, help="Financial year, e.g. 2025-26")
    parser.add_argument("--as-of", dest="as_of",
                        help="Scenario date YYYY-MM-DD (default: today, clamped "
                             "into the FY window)")
    parser.add_argument("--regime", choices=["old", "new"],
                        help="Tax regime, if known")
    parser.add_argument("--salary-income", type=float, dest="salary_income")
    parser.add_argument("--deductions", type=float)
    parser.add_argument("--normalization-report",
                        help="normalization_report.json (surfaces out-of-scope "
                             "exclusions in the report)")
    parser.add_argument("--out", help="Write the markdown report here "
                                       "(default: stdout)")
    args = parser.parse_args(argv)

    try:
        lots = nh.load_normalized_holdings(args.holdings) if args.holdings else []
        if args.gains:
            sales, carried = ccg.load_gains_csv(Path(args.gains))
        else:
            sales, carried = [], []
        as_of = date.fromisoformat(args.as_of) if args.as_of else date.today()
        ccg.get_fy_rules(args.fy)  # fail fast with a clean message on a bad --fy

        exclusions = []
        if args.normalization_report:
            report_data = json.loads(Path(args.normalization_report)
                                     .read_text(encoding="utf-8"))
            exclusions = report_data.get("exclusions", [])
    except (ccg.UnsupportedFinancialYearError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    profile = {}
    if args.regime:
        profile["regime"] = args.regime
    if args.salary_income is not None:
        profile["salary_income"] = args.salary_income
    if args.deductions is not None:
        profile["deductions"] = args.deductions

    sim = run_simulation(lots, sales, carried, args.fy, as_of,
                         profile=profile or None, exclusions=exclusions)
    report = build_report(sim)

    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print(f"Report written to {args.out} "
              f"(overall confidence: {sim.confidence})")
    else:
        sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
