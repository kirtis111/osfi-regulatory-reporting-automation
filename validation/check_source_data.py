"""
Pre-run data quality checks. Run before dbt to catch source problems early.
Fails loudly with a useful message rather than silently producing wrong ratios.

Not trying to be exhaustive — just catching the things that have actually
caused problems: truncated file loads, date format drift, PD > 1 from a
system migration, duplicate month-end rows.
"""

import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, str(Path(__file__).parents[1]))
from config import DATA_RAW, REPORTING_MONTH

ERRORS = []


def check(condition: bool, msg: str):
    if not condition:
        ERRORS.append(msg)


def validate_balance_sheet():
    path = DATA_RAW / "bank_balance_sheet.csv"
    assert path.exists(), f"Missing: {path}"

    bs = pd.read_csv(path)

    check(set(bs.columns) == {
        "report_date", "asset_class", "gross_exposure_cad",
        "provision_amount", "book_value_cad", "segment"
    }, "balance_sheet: unexpected columns")

    check(bs["report_date"].notna().all(),  "balance_sheet: null report_date")
    check(bs["asset_class"].notna().all(),  "balance_sheet: null asset_class")
    check((bs["gross_exposure_cad"] > 0).all(), "balance_sheet: non-positive gross_exposure_cad")
    check((bs["provision_amount"] >= 0).all(),  "balance_sheet: negative provision_amount")
    check((bs["gross_exposure_cad"] >= bs["provision_amount"]).all(),
          "balance_sheet: provision exceeds gross exposure")

    # duplicate (date, class) pairs would double-count RWA
    dupes = bs.duplicated(subset=["report_date", "asset_class"]).sum()
    check(dupes == 0, f"balance_sheet: {dupes} duplicate (report_date, asset_class) rows")

    expected_classes = {
        "residential_mortgage", "commercial_real_estate", "corporate",
        "retail_consumer", "sovereign", "financial_institution", "equity", "other",
    }
    unexpected = set(bs["asset_class"].unique()) - expected_classes
    check(not unexpected, f"balance_sheet: unexpected asset_class values: {unexpected}")

    # make sure reporting_month is actually present
    check(
        REPORTING_MONTH in bs["report_date"].values,
        f"balance_sheet: reporting_month {REPORTING_MONTH} not found in data"
    )


def validate_loan_portfolio():
    path = DATA_RAW / "loan_portfolio.csv"
    assert path.exists(), f"Missing: {path}"

    lp = pd.read_csv(path, parse_dates=["origination_date", "maturity_date"])

    check(lp["loan_id"].notna().all(),     "loans: null loan_id")
    check(lp["loan_id"].nunique() == len(lp), "loans: duplicate loan_ids")

    check(((lp["pd_band"] >= 0) & (lp["pd_band"] <= 1)).all(),
          "loans: pd_band outside [0, 1] — probably expressed as % instead of decimal")
    check(((lp["lgd_estimate"] >= 0) & (lp["lgd_estimate"] <= 1)).all(),
          "loans: lgd_estimate outside [0, 1]")
    check((lp["outstanding_balance_cad"] >= 0).all(),
          "loans: negative outstanding balance")
    check((lp["maturity_date"] > lp["origination_date"]).all(),
          "loans: maturity_date before origination_date")

    # row count sanity — too few suggests a truncated file
    check(len(lp) >= 500, f"loans: only {len(lp)} rows — possible truncated file")


def validate_market_positions():
    path = DATA_RAW / "market_positions.csv"
    assert path.exists(), f"Missing: {path}"

    mp = pd.read_csv(path)

    check(mp["report_date"].notna().all(),     "positions: null report_date")
    check((mp["notional_cad"] > 0).all(),      "positions: non-positive notional")
    check(mp["instrument_type"].notna().all(), "positions: null instrument_type")

    check(
        REPORTING_MONTH in mp["report_date"].values,
        f"positions: reporting_month {REPORTING_MONTH} not found"
    )


if __name__ == "__main__":
    print(f"Validating source data for {REPORTING_MONTH} ...")
    validate_balance_sheet()
    validate_loan_portfolio()
    validate_market_positions()

    if ERRORS:
        print(f"\n{len(ERRORS)} validation error(s):")
        for e in ERRORS:
            print(f"  ERROR: {e}")
        sys.exit(1)
    else:
        print("All checks passed.")
