#!/usr/bin/env python3
"""Normalize broker/mutual-fund exports into stable holdings and transactions tables.

Input: broker-style CSV / Excel (.xlsx, needs openpyxl) / JSON holdings exports
with messy, vendor-specific headers. Output: the documented schema below, one
row per TAX LOT, plus a normalization report listing excluded (out-of-scope)
rows and data-quality warnings.

Normalized holdings schema (schema_version 1, one row = one tax lot):
    lot_id                  stable id, e.g. L001
    instrument_id           ticker / scheme code
    isin                    ISIN if provided, else blank
    name                    instrument name
    asset_type              'equity' (listed shares/ETF) or 'equity_mf'
    units                   float
    purchase_date           ISO date or blank if unknown
    cost_per_unit           float or blank if unknown
    current_price_per_unit  float or blank
    exit_load_pct           DECIMAL FRACTION (1% -> 0.01) or blank
    exit_load_min_days      int or blank
    cost_basis_quality      'lot' | 'average_cost_assumed' | 'incomplete'
    source                  provenance of the row

Lot integrity rule: when lot-level rows exist they are preserved as-is - the
normalizer NEVER silently collapses them to an average cost. Average-cost data
is accepted only when that is all the input offers, and it is flagged
('average_cost_assumed') so the simulator lowers its confidence.

Out of scope (excluded, politely, with reasons): F&O/derivatives, crypto/VDAs,
RSU/ESOP/ESPP, foreign shares, real estate, and non-equity-oriented funds
(debt/gilt/liquid/hybrid/gold). See references/data-requirements.md.

Extension point: PDF parsing (broker contract notes, CAS PDFs) is deliberately
NOT implemented in the MVP. To add a parser, contribute a function that yields
raw row dicts and route it from `_read_rows()` - see CONTRIBUTING.md.

CLI:
    python normalize_holdings.py --in holdings.csv [--transactions ledger.csv] --out-dir out/
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

SCHEMA_VERSION = 1

HOLDINGS_SCHEMA_COLUMNS = [
    "lot_id", "instrument_id", "isin", "name", "asset_type", "units",
    "purchase_date", "cost_per_unit", "current_price_per_unit",
    "exit_load_pct", "exit_load_min_days", "cost_basis_quality", "source",
]

TRANSACTIONS_SCHEMA_COLUMNS = [
    "instrument_id", "units", "purchase_date", "sale_date",
    "cost_per_unit", "sale_price_per_unit", "charges_allocated",
]

# Vendor header -> canonical field. Keys are lowercased, stripped headers.
HEADER_ALIASES = {
    "instrument_id": {"symbol", "ticker", "scrip", "instrument", "scheme code", "code",
                      "trading symbol"},
    "isin": {"isin", "isin code"},
    "name": {"name", "scheme name", "company name", "security name", "instrument name"},
    "asset_type": {"category", "type", "asset type", "asset class", "segment",
                   "instrument type"},
    "units": {"qty", "quantity", "units", "unit balance", "closing balance",
              "qty available", "net qty"},
    "purchase_date": {"purchase dt", "purchase date", "buy date", "date of purchase",
                      "acquired on", "trade date", "investment date"},
    "cost_per_unit": {"buy price", "purchase price", "cost", "cost per unit",
                      "purchase nav", "buy nav", "price", "buy avg"},
    "avg_cost_per_unit": {"avg cost", "average cost", "avg price", "average price",
                          "avg nav", "average nav"},
    "current_price_per_unit": {"ltp", "current price", "cmp", "nav", "current nav",
                               "market price", "last price", "closing price"},
    "exit_load_pct": {"exit load %", "exit load pct", "exit load"},
    "exit_load_min_days": {"exit load days", "exit load period", "exit load period days"},
}

# Out-of-scope detection: (compiled pattern over category+name+symbol, label).
_OUT_OF_SCOPE_PATTERNS = [
    (re.compile(r"\bf\s*&\s*o\b|\bfno\b|\bfutures?\b|-fut\b|\bfut\b|\boptions?\b|"
                r"derivativ", re.I),
     "Futures & Options (F&O) / derivatives"),
    (re.compile(r"crypto|bitcoin|\bbtc\b|ethereum|\beth\b|\bvda\b", re.I),
     "Crypto / virtual digital assets"),
    (re.compile(r"\brsus?\b|\besop\b|\bespp\b|employer stock", re.I),
     "Employer stock plans (RSU/ESOP/ESPP)"),
    (re.compile(r"us stock|\bforeign\b|\bnasdaq\b|\bnyse\b|international|overseas|"
                r"\bus equity\b|\baapl\b|global fund", re.I),
     "Foreign shares / overseas funds"),
    (re.compile(r"real estate|\bproperty\b|\breit\b|\binvit\b", re.I),
     "Real estate / REIT / InvIT"),
    (re.compile(r"\bdebt\b|\bgilt\b|\bliquid\b|\bbond\b|overnight|money market|"
                r"\bfmp\b|arbitrage|hybrid|\bgold\b|\bsilver\b|commodit", re.I),
     "Non-equity-oriented funds (debt/gilt/liquid/hybrid/gold)"),
]

_FUND_RE = re.compile(r"mutual fund|\bmf\b|\bfund\b|\bfof\b", re.I)
_EQUITY_RE = re.compile(r"equity|equities|\bstock\b|\bshares?\b|\betf\b|\bbees\b|"
                        r"index|nifty|sensex|flexi ?cap|small ?cap|mid ?cap|"
                        r"large ?cap|\belss\b", re.I)

OUT_OF_SCOPE_SUFFIX = (" holdings are out of scope for this skill's MVP, which covers "
                       "Indian listed equity shares and equity-oriented mutual funds "
                       "only. This row was excluded from the analysis - please review "
                       "it separately with your CA or adviser.")


@dataclass
class Lot:
    lot_id: str
    instrument_id: str
    isin: str
    name: str
    asset_type: str
    units: float
    purchase_date: date
    cost_per_unit: float
    current_price_per_unit: float
    exit_load_pct: float = None
    exit_load_min_days: int = None
    cost_basis_quality: str = "lot"
    source: str = ""


@dataclass
class NormalizationResult:
    lots: list = field(default_factory=list)
    exclusions: list = field(default_factory=list)   # [{"instrument", "reason"}]
    warnings: list = field(default_factory=list)
    transactions: list = field(default_factory=list)  # realized sales from a ledger


# --- Parsing helpers ---------------------------------------------------------------

_DATE_FORMATS = ["%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y"]


def parse_date_flexible(value):
    """Parse ISO first, then common Indian broker formats (day-first)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognized date format: {value!r}")


def parse_number(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("%", "")
    text = re.sub(r"(?i)^(inr|rs\.?|₹)\s*", "", text)
    if not text:
        return None
    return float(text)


def _canonical_headers(row: dict) -> dict:
    """Map one raw row's vendor headers to canonical field names."""
    mapped = {}
    for raw_key, value in row.items():
        if raw_key is None:
            continue
        key = str(raw_key).strip().lower().rstrip(".")
        for canonical, aliases in HEADER_ALIASES.items():
            if key in aliases:
                mapped.setdefault(canonical, value)
                break
    return mapped


def classify_asset_type(category: str, name: str = "", symbol: str = ""):
    """Return (asset_type, None) for supported rows or (None, polite_reason)."""
    text = f"{category or ''} {name or ''} {symbol or ''}"
    for pattern, label in _OUT_OF_SCOPE_PATTERNS:
        if pattern.search(text):
            return None, f"{label}{OUT_OF_SCOPE_SUFFIX}"
    if _FUND_RE.search(text):
        if _EQUITY_RE.search(text):
            return "equity_mf", None
        return None, ("Funds that could not be confirmed as equity-oriented"
                      + OUT_OF_SCOPE_SUFFIX)
    if _EQUITY_RE.search(text):
        return "equity", None
    # Unknown category: assume a listed equity share, but say so.
    return "equity", "assumed_equity"


# --- Core normalization ---------------------------------------------------------------

def normalize_rows(rows: list) -> NormalizationResult:
    result = NormalizationResult()
    lot_seq = 0
    for i, raw in enumerate(rows, start=1):
        row = _canonical_headers(raw)
        instrument = str(row.get("instrument_id") or "").strip()
        name = str(row.get("name") or "").strip()
        if not instrument and not name:
            continue  # blank/padding row
        label = instrument or name

        asset_type, note = classify_asset_type(
            str(row.get("asset_type") or ""), name, instrument)
        if asset_type is None:
            result.exclusions.append({"instrument": label, "reason": note})
            continue
        if note == "assumed_equity":
            result.warnings.append(
                f"{label}: no asset category provided - assumed to be a listed "
                f"equity share. Correct the input if this is wrong.")

        units = parse_number(row.get("units"))
        if units is None or units == 0:
            result.warnings.append(f"{label}: row has no units - skipped.")
            continue

        quality = "lot"
        cost = parse_number(row.get("cost_per_unit"))
        if cost is None:
            avg_cost = parse_number(row.get("avg_cost_per_unit"))
            if avg_cost is not None:
                cost = avg_cost
                quality = "average_cost_assumed"
                result.warnings.append(
                    f"{label}: only an average cost was provided - average-cost "
                    f"basis assumed instead of true tax lots. Provide the "
                    f"transaction ledger to recover lot-level costs.")
            else:
                quality = "incomplete"
                result.warnings.append(
                    f"{label}: cost basis missing - this lot cannot be simulated "
                    f"with confidence.")

        try:
            purchase = parse_date_flexible(row.get("purchase_date"))
        except ValueError as exc:
            purchase = None
            result.warnings.append(f"{label}: {exc}")
        if purchase is None:
            quality = "incomplete" if quality == "lot" else quality
            result.warnings.append(
                f"{label}: purchase date missing - the holding period (and hence "
                f"STCG/LTCG classification) cannot be determined.")

        exit_load_pct = parse_number(row.get("exit_load_pct"))
        if exit_load_pct is not None:
            exit_load_pct = exit_load_pct / 100.0  # input columns are percent-labelled
        exit_load_days = parse_number(row.get("exit_load_min_days"))

        lot_seq += 1
        result.lots.append(Lot(
            lot_id=f"L{lot_seq:03d}",
            instrument_id=instrument or name,
            isin=str(row.get("isin") or "").strip(),
            name=name,
            asset_type=asset_type,
            units=units,
            purchase_date=purchase,
            cost_per_unit=cost,
            current_price_per_unit=parse_number(row.get("current_price_per_unit")),
            exit_load_pct=exit_load_pct,
            exit_load_min_days=int(exit_load_days) if exit_load_days else None,
            cost_basis_quality=quality,
            source=f"input row {i}",
        ))
    return result


def rebuild_lots_from_transactions(txns: list, warnings_out: list = None):
    """Rebuild open tax lots and realized sales from a buy/sell ledger, FIFO.

    Each transaction dict needs: date, instrument_id, action
    (buy|sip|dividend_reinvest|sell), units, price_per_unit, charges.
    Returns (open_lots, realized_sales). Never averages: every acquisition
    event (including each SIP instalment and dividend reinvestment) is its own lot.
    Data-quality notes (oversells, unknown actions) are appended to `warnings_out`.
    """
    open_lots_by_instrument = {}
    realized = []
    warnings = warnings_out if warnings_out is not None else []

    def keyfn(t):
        return (str(t.get("instrument_id", "")), parse_date_flexible(t.get("date")))

    for txn in sorted(txns, key=keyfn):
        instrument = str(txn.get("instrument_id", "")).strip()
        action = str(txn.get("action", "")).strip().lower()
        units = parse_number(txn.get("units")) or 0.0
        price = parse_number(txn.get("price_per_unit"))
        charges = parse_number(txn.get("charges")) or 0.0
        when = parse_date_flexible(txn.get("date"))
        queue = open_lots_by_instrument.setdefault(instrument, [])

        if action in ("buy", "sip", "dividend_reinvest"):
            queue.append({"units": units, "cost_per_unit": price, "date": when})
        elif action == "sell":
            to_sell = units
            while to_sell > 1e-9 and queue:
                lot = queue[0]
                take = min(lot["units"], to_sell)
                realized.append({
                    "instrument_id": instrument,
                    "units": take,
                    "purchase_date": lot["date"].isoformat(),
                    "sale_date": when.isoformat(),
                    "cost_per_unit": lot["cost_per_unit"],
                    "sale_price_per_unit": price,
                    "charges_allocated": round(charges * take / units, 2) if units else 0.0,
                })
                lot["units"] -= take
                to_sell -= take
                if lot["units"] <= 1e-9:
                    queue.pop(0)
            if to_sell > 1e-9:
                warnings.append(
                    f"{instrument}: ledger sells {to_sell} more units than were "
                    f"bought - oversell ignored. Check the ledger for missing buys.")
        else:
            warnings.append(f"{instrument}: unknown transaction action {action!r} skipped.")

    open_lots = []
    seq = 0
    for instrument, queue in open_lots_by_instrument.items():
        for entry in queue:
            seq += 1
            open_lots.append(Lot(
                lot_id=f"T{seq:03d}", instrument_id=instrument, isin="", name="",
                asset_type="equity", units=round(entry["units"], 6),
                purchase_date=entry["date"], cost_per_unit=entry["cost_per_unit"],
                current_price_per_unit=None, cost_basis_quality="lot",
                source="transaction ledger",
            ))
    return open_lots, realized


# --- File I/O -----------------------------------------------------------------------

def _read_rows(path: Path) -> list:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with open(path, newline="", encoding="utf-8-sig") as fh:
            return list(csv.DictReader(fh))
    if suffix == ".json":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("JSON input must be a list of row objects")
        return data
    if suffix in (".xlsx", ".xlsm"):
        try:
            import openpyxl
        except ImportError:
            raise SystemExit(
                "Excel input requires openpyxl (pip install -r requirements.txt), "
                "or export the sheet as CSV instead.")
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            ws = wb.active
            rows_iter = ws.iter_rows(values_only=True)
            headers = [str(h) if h is not None else "" for h in next(rows_iter)]
            return [dict(zip(headers, row)) for row in rows_iter]
        finally:
            wb.close()  # read-only mode holds the file handle open otherwise
    raise ValueError(f"unsupported input format {suffix!r} - use CSV, JSON or XLSX. "
                     f"(PDF parsing is a planned extension; see CONTRIBUTING.md.)")


def normalize_file(path, transactions_path=None) -> NormalizationResult:
    path = Path(path)
    result = normalize_rows(_read_rows(path))

    if transactions_path:
        txn_lots, realized = rebuild_lots_from_transactions(
            _read_rows(Path(transactions_path)), warnings_out=result.warnings)
        rebuilt_instruments = {l.instrument_id for l in txn_lots}
        enrich = {l.instrument_id: l for l in result.lots
                  if l.instrument_id in rebuilt_instruments}
        kept = [l for l in result.lots if l.instrument_id not in rebuilt_instruments]
        if enrich:
            result.warnings.append(
                "Lots for " + ", ".join(sorted(enrich))
                + " were rebuilt from the transaction ledger; the aggregate holdings "
                  "rows for those instruments were replaced (ledger data wins).")
        for lot in txn_lots:
            src = enrich.get(lot.instrument_id)
            if src is not None:
                lot.isin, lot.name = src.isin, src.name
                lot.asset_type = src.asset_type
                lot.current_price_per_unit = src.current_price_per_unit
                lot.exit_load_pct = src.exit_load_pct
                lot.exit_load_min_days = src.exit_load_min_days
        result.lots = kept + txn_lots
        result.transactions = realized
    return result


def load_normalized_holdings(path) -> list:
    """Read a normalized_holdings.csv (this module's own output schema) into Lots."""
    lots = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            lots.append(Lot(
                lot_id=row["lot_id"],
                instrument_id=row["instrument_id"],
                isin=row.get("isin", ""),
                name=row.get("name", ""),
                asset_type=row["asset_type"],
                units=float(row["units"]),
                purchase_date=(date.fromisoformat(row["purchase_date"])
                               if row.get("purchase_date") else None),
                cost_per_unit=(float(row["cost_per_unit"])
                               if row.get("cost_per_unit") else None),
                current_price_per_unit=(float(row["current_price_per_unit"])
                                        if row.get("current_price_per_unit") else None),
                exit_load_pct=(float(row["exit_load_pct"])
                               if row.get("exit_load_pct") else None),
                exit_load_min_days=(int(float(row["exit_load_min_days"]))
                                    if row.get("exit_load_min_days") else None),
                cost_basis_quality=row.get("cost_basis_quality", "lot"),
                source=row.get("source", ""),
            ))
    return lots


def write_outputs(result: NormalizationResult, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    with open(out_dir / "normalized_holdings.csv", "w", newline="",
              encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(HOLDINGS_SCHEMA_COLUMNS)
        for lot in result.lots:
            writer.writerow([
                lot.lot_id, lot.instrument_id, lot.isin, lot.name, lot.asset_type,
                lot.units,
                lot.purchase_date.isoformat() if lot.purchase_date else "",
                lot.cost_per_unit if lot.cost_per_unit is not None else "",
                (lot.current_price_per_unit
                 if lot.current_price_per_unit is not None else ""),
                lot.exit_load_pct if lot.exit_load_pct is not None else "",
                lot.exit_load_min_days if lot.exit_load_min_days is not None else "",
                lot.cost_basis_quality, lot.source,
            ])

    if result.transactions:
        with open(out_dir / "normalized_transactions.csv", "w", newline="",
                  encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=TRANSACTIONS_SCHEMA_COLUMNS)
            writer.writeheader()
            writer.writerows(result.transactions)

    report = {
        "schema_version": SCHEMA_VERSION,
        "lot_count": len(result.lots),
        "exclusions": result.exclusions,
        "warnings": result.warnings,
    }
    (out_dir / "normalization_report.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Normalize broker/MF holdings exports into the documented "
                    "tax-lot schema plus a data-quality report.")
    parser.add_argument("--in", dest="infile", required=True,
                        help="Holdings export (CSV/XLSX/JSON)")
    parser.add_argument("--transactions", help="Optional buy/sell ledger "
                        "(CSV/XLSX/JSON) for lot recovery")
    parser.add_argument("--out-dir", required=True, help="Output directory")
    args = parser.parse_args(argv)

    try:
        result = normalize_file(args.infile, args.transactions)
        write_outputs(result, Path(args.out_dir))
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"Normalized {len(result.lots)} lot(s) -> {args.out_dir}")
    if result.exclusions:
        print(f"Excluded {len(result.exclusions)} out-of-scope row(s):")
        for exc in result.exclusions:
            print(f"  - {exc['instrument']}: {exc['reason']}")
    for w in result.warnings:
        print(f"  warning: {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
