"""
RWA computation under OSFI CAR Standardized Approach.

Two inputs: the loan portfolio (loan-level EAD) and the balance sheet
aggregate (for sovereign/equity/other items not at loan level).
Output: a dict with credit_rwa, market_rwa, operational_rwa, total_rwa.

The risk weight join uses (asset_class, counterparty_type, credit_rating_bucket).
The rating bucket is derived from the PD band — this is a proxy for the
internal rating-to-regulatory-grade mapping that a real bank would have.
"""

from pathlib import Path
import pandas as pd

import sys
sys.path.insert(0, str(Path(__file__).parents[1]))
from config import DATA_REF


def load_risk_weights():
    return pd.read_csv(DATA_REF / "risk_weight_lookup.csv")


def _pd_to_rating_bucket(row) -> str:
    """Map PD band to a credit rating bucket for the SA risk weight lookup.

    Based on BCBS Table 7 (SA for corporates) proxied to PD ranges.
    For retail/mortgage, we map to the LTV-proxy buckets.
    """
    ac = row["asset_class"]
    pd_val = row["pd_band"]
    is_npa = row.get("is_npa", False)

    if is_npa:
        collateral = row.get("collateral_type", "unsecured")
        if collateral in ("residential_property", "commercial_property", "cash_collateral"):
            return "defaulted_secured"
        return "defaulted_unsecured"

    if ac == "corporate":
        if pd_val <= 0.001:  return "aaa_to_aa"
        if pd_val <= 0.005:  return "a_plus_to_a"
        if pd_val <= 0.020:  return "bbb_plus_to_bbb"
        if pd_val <= 0.100:  return "bb_plus_to_b"
        return "below_b"

    if ac == "financial_institution":
        if pd_val <= 0.001:  return "aaa_to_aa"
        if pd_val <= 0.003:  return "a_plus_to_a"
        if pd_val <= 0.015:  return "bbb_plus_to_bbb"
        if pd_val <= 0.080:  return "bb_plus_to_b"
        return "below_b"

    if ac == "residential_mortgage":
        # approximating LTV from PD — no actual LTV in the dataset
        if pd_val <= 0.005:  return "uninsured_ltvle65"
        if pd_val <= 0.015:  return "uninsured_ltv6680"
        if pd_val <= 0.040:  return "uninsured_ltv8190"
        return "uninsured_ltv91plus"

    if ac == "commercial_real_estate":
        return "investment_grade" if pd_val <= 0.010 else "speculative"

    if ac == "retail_consumer":
        return "qualifying_revolving" if pd_val <= 0.060 else "other_retail"

    return "unrated"


def credit_rwa_from_loans(lp: pd.DataFrame, rw: pd.DataFrame) -> pd.DataFrame:
    """Loan-level credit RWA using SA risk weights.

    Provisions don't reduce RWA here — they reduce CET1 capital through the
    deduction mechanism. Common mistake when first implementing this. See
    OSFI CAR §49 footnote 9.
    """
    lp = lp.copy()

    # flag NPAs: PD > 15% or past maturity
    today = pd.Timestamp("2024-06-30")
    lp["is_npa"] = (
        (lp["pd_band"] > 0.15) |
        (pd.to_datetime(lp["maturity_date"]) < today)
    )

    lp["credit_rating_bucket"] = lp.apply(_pd_to_rating_bucket, axis=1)

    merged = lp.merge(
        rw[["asset_class", "counterparty_type", "credit_rating_bucket", "risk_weight_pct"]],
        on=["asset_class", "counterparty_type", "credit_rating_bucket"],
        how="left",
    )

    # fallback to 100% if no match — consistent with unrated corporate treatment
    merged["risk_weight_pct"] = merged["risk_weight_pct"].fillna(100.0)
    merged["rwa_cad"] = merged["outstanding_balance_cad"] * merged["risk_weight_pct"] / 100.0

    return merged[["loan_id", "asset_class", "outstanding_balance_cad",
                   "credit_rating_bucket", "risk_weight_pct", "rwa_cad"]]


def credit_rwa_from_balance_sheet(bs: pd.DataFrame, rw: pd.DataFrame) -> pd.DataFrame:
    """Balance sheet RWA for items not represented at loan level (sovereign, equity, other)."""
    bs_items = bs[bs["asset_class"].isin(["sovereign", "equity", "other"])].copy()

    # sovereign: 0% for GoC/provincial, 100% for unrated — using balance sheet segment as proxy
    rw_map = {"sovereign": 0, "equity": 100, "other": 100}
    bs_items["risk_weight_pct"] = bs_items["asset_class"].map(rw_map)
    bs_items["rwa_cad"] = bs_items["gross_exposure_cad"] * bs_items["risk_weight_pct"] / 100.0
    return bs_items[["asset_class", "gross_exposure_cad", "risk_weight_pct", "rwa_cad"]]


def operational_rwa(bs: pd.DataFrame) -> float:
    """Basic Indicator Approach: RWA = (alpha × GI) / min_cap_ratio.

    alpha = 15%, GI proxy = 2.8% of total assets. OSFI CAR Ch.17 §634.
    Not great for banks with non-standard income profiles but fine for this.
    """
    total_assets = bs["gross_exposure_cad"].sum()
    gi_proxy = total_assets * 0.028
    op_charge = gi_proxy * 0.15
    return round(op_charge / 0.08, 2)


# market risk proxy rates by instrument type
# rough approximation of FRTB SA delta risk charges — overstates by design
_MR_RATES = {
    "government_bond":          0.005,
    "provincial_bond":          0.010,
    "corporate_bond":           0.030,
    "equity_security":          0.320,
    "fx_forward":               0.060,
    "interest_rate_swap":       0.015,
    "credit_default_swap":      0.050,
    "mortgage_backed_security": 0.025,
}


def market_rwa(positions: pd.DataFrame) -> float:
    """Trading book capital charge proxy, converted to RWA equivalent.

    This is nowhere near a real FRTB SA calculation — it's a notional×rate
    shortcut. Good enough for the B-CAR approximation.
    """
    trading = positions[positions["instrument_type"].isin(_MR_RATES)]
    charge = (trading["notional_cad"] * trading["instrument_type"].map(_MR_RATES)).sum()
    return round(charge / 0.08, 2)


def compute_all(lp: pd.DataFrame, bs: pd.DataFrame,
                positions: pd.DataFrame) -> dict:
    rw = load_risk_weights()

    loan_rwa_df = credit_rwa_from_loans(lp, rw)
    bs_rwa_df   = credit_rwa_from_balance_sheet(bs, rw)

    credit  = round(loan_rwa_df["rwa_cad"].sum() + bs_rwa_df["rwa_cad"].sum(), 2)
    market  = market_rwa(positions)
    op      = operational_rwa(bs)
    total   = round(credit + market + op, 2)

    return {
        "credit_rwa_cad":      credit,
        "market_rwa_cad":      market,
        "operational_rwa_cad": op,
        "total_rwa_cad":       total,
        "total_assets_cad":    round(bs["gross_exposure_cad"].sum(), 2),
        "_loan_detail":        loan_rwa_df,
        "_bs_detail":          bs_rwa_df,
    }
