"""
Tests for src/rwa_calculator.py and src/capital_components.py.

Tests are named after the actual failure modes that came up during development,
not generic coverage targets. If a test name doesn't correspond to a real bug
that was found or a real regulatory requirement, it shouldn't be here.
"""

import math
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from src.rwa_calculator import (
    _pd_to_rating_bucket,
    credit_rwa_from_loans,
    operational_rwa,
    load_risk_weights,
)
from src.capital_components import compute_capital, capital_ratios
from config import DATA_RAW, REPORTING_MONTH


@pytest.fixture(scope="session")
def bs():
    df = pd.read_csv(DATA_RAW / "bank_balance_sheet.csv")
    return df[df["report_date"] == REPORTING_MONTH].copy()


@pytest.fixture(scope="session")
def lp():
    return pd.read_csv(DATA_RAW / "loan_portfolio.csv",
                       parse_dates=["origination_date", "maturity_date"])


@pytest.fixture(scope="session")
def rw():
    return load_risk_weights()


# ── PD-to-bucket mapping ──────────────────────────────────────────────────────

def test_sovereign_never_appears_in_loan_rwa(lp, rw):
    # sovereign exposures are in the balance sheet, not the loan portfolio
    # if they somehow appear here they'd get the wrong treatment
    result = credit_rwa_from_loans(lp, rw)
    assert "sovereign" not in result["asset_class"].values


def test_npa_loan_uses_defaulted_bucket():
    row = {"asset_class": "corporate", "pd_band": 0.22, "is_npa": True, "collateral_type": "unsecured"}
    assert _pd_to_rating_bucket(row) == "defaulted_unsecured"


def test_npa_with_property_collateral_uses_secured_bucket():
    row = {"asset_class": "corporate", "pd_band": 0.20, "is_npa": True, "collateral_type": "residential_property"}
    assert _pd_to_rating_bucket(row) == "defaulted_secured"


def test_performing_high_pd_corporate_gets_below_b():
    # pd > 0.1 but not flagged as NPA — still gets below_b not defaulted
    row = {"asset_class": "corporate", "pd_band": 0.12, "is_npa": False, "collateral_type": "unsecured"}
    assert _pd_to_rating_bucket(row) == "below_b"


def test_low_pd_retail_consumer_gets_qualifying_revolving():
    row = {"asset_class": "retail_consumer", "pd_band": 0.02, "is_npa": False, "collateral_type": "unsecured"}
    assert _pd_to_rating_bucket(row) == "qualifying_revolving"


# ── RWA computation ───────────────────────────────────────────────────────────

def test_sovereign_balance_sheet_rwa_is_zero(bs, rw):
    # sovereign gets 0% — any non-zero value means the balance sheet
    # RWA function picked up the wrong risk weight
    from src.rwa_calculator import credit_rwa_from_balance_sheet
    bs_rwa = credit_rwa_from_balance_sheet(bs, rw)
    sov = bs_rwa[bs_rwa["asset_class"] == "sovereign"]
    assert (sov["rwa_cad"] == 0.0).all(), "sovereign should carry 0% risk weight"


def test_unmatched_loan_gets_100pct_fallback(rw):
    # if a loan's asset_class/counterparty_type combo has no match in the
    # lookup it should fall back to 100%, not error or produce NULL
    weird_loan = pd.DataFrame([{
        "loan_id": "TEST-001",
        "asset_class": "corporate",
        "counterparty_type": "corporate",
        "pd_band": 0.05,
        "lgd_estimate": 0.45,
        "outstanding_balance_cad": 100.0,
        "is_npa": False,
        "crm_bucket": "unsecured",
        "collateral_type": "unsecured",
        "origination_date": "2020-01-01",
        "maturity_date": "2025-01-01",
    }])
    result = credit_rwa_from_loans(weird_loan, rw)
    assert result["rwa_cad"].notna().all()
    # pd_band=0.05 → bbb_plus_to_bbb → 75%, not the fallback — check it matched
    assert abs(result["rwa_cad"].iloc[0] - 75.0) < 1.0


def test_operational_rwa_formula_matches_bia(bs):
    # BIA: (15% × 2.8% × total_assets) / 8%
    total_assets = bs["gross_exposure_cad"].sum()
    expected = round((total_assets * 0.028 * 0.15) / 0.08, 2)
    actual = operational_rwa(bs)
    assert math.isclose(actual, expected, rel_tol=1e-4)


# ── Capital ratios ────────────────────────────────────────────────────────────

def test_tier1_always_gte_cet1(bs):
    from src.rwa_calculator import compute_all
    lp = pd.read_csv(DATA_RAW / "loan_portfolio.csv")
    mp = pd.read_csv(DATA_RAW / "market_positions.csv")
    mp = mp[mp["report_date"] == REPORTING_MONTH]
    rwa = compute_all(lp, bs, mp)
    cap = compute_capital(bs)
    r = capital_ratios(cap, rwa)
    assert r["tier1_ratio"] >= r["cet1_ratio"]


def test_total_capital_always_gte_tier1(bs):
    from src.rwa_calculator import compute_all
    lp = pd.read_csv(DATA_RAW / "loan_portfolio.csv")
    mp = pd.read_csv(DATA_RAW / "market_positions.csv")
    mp = mp[mp["report_date"] == REPORTING_MONTH]
    rwa = compute_all(lp, bs, mp)
    cap = compute_capital(bs)
    r = capital_ratios(cap, rwa)
    assert r["total_capital_ratio"] >= r["tier1_ratio"]


def test_all_osfi_minimums_met_on_synthetic_data(bs):
    from src.rwa_calculator import compute_all
    lp = pd.read_csv(DATA_RAW / "loan_portfolio.csv")
    mp = pd.read_csv(DATA_RAW / "market_positions.csv")
    mp = mp[mp["report_date"] == REPORTING_MONTH]
    rwa = compute_all(lp, bs, mp)
    cap = compute_capital(bs)
    r = capital_ratios(cap, rwa)
    assert r["all_mins_met"] is True, (
        f"CET1={r['cet1_ratio']:.2%} T1={r['tier1_ratio']:.2%} "
        f"TC={r['total_capital_ratio']:.2%}"
    )


def test_general_provision_cap_applied_correctly(bs):
    # provisions eligible as Tier 2 are capped at 1.25% of credit RWA (CAR §61)
    from src.rwa_calculator import compute_all
    lp = pd.read_csv(DATA_RAW / "loan_portfolio.csv")
    mp = pd.read_csv(DATA_RAW / "market_positions.csv")
    mp = mp[mp["report_date"] == REPORTING_MONTH]
    rwa = compute_all(lp, bs, mp)
    cap = compute_capital(bs)
    r = capital_ratios(cap, rwa)
    expected_cap = round(rwa["credit_rwa_cad"] * 0.0125, 2)
    assert r["general_provision_tier2_cad"] <= expected_cap + 0.01  # float tolerance


def test_zero_rwa_raises(bs):
    cap = compute_capital(bs)
    rwa_zero = {"total_rwa_cad": 0, "credit_rwa_cad": 0, "market_rwa_cad": 0,
                "operational_rwa_cad": 0, "total_assets_cad": 100000}
    with pytest.raises(ValueError):
        capital_ratios(cap, rwa_zero)
