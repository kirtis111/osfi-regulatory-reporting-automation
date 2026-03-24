"""
Computes capital amounts from the balance sheet.

In a real implementation this reads from the bank's equity/liabilities
schedule and chart-of-accounts mapping. Here we derive capital amounts
from total assets using calibrated ratios — good enough for an approximation,
not suitable for actual OSFI filing.
"""

from pathlib import Path
import pandas as pd

import sys
sys.path.insert(0, str(Path(__file__).parents[1]))
from config import OSFI_MIN_CET1, OSFI_MIN_TIER1, OSFI_MIN_TOTAL_CAP, CCB


# Ratios calibrated to produce ~13% CET1 for Northern Shield's ~$200B asset base.
# These are derived from industry benchmarks for mid-size Schedule I banks.
# Adjust if regenerating with a different TOTAL_ASSETS.
_CET1_TO_ASSETS    = 0.0685
_AT1_TO_CET1       = 0.12
_TIER2_TO_CET1     = 0.16
_DEDUCTIONS_TO_CET1 = 0.04


def compute_capital(bs: pd.DataFrame) -> dict:
    """Returns a dict of capital amounts in CAD millions."""
    total_assets = bs["gross_exposure_cad"].sum()
    total_provisions = bs["provision_amount"].sum()

    gross_cet1  = round(total_assets * _CET1_TO_ASSETS, 2)
    deductions  = round(gross_cet1 * _DEDUCTIONS_TO_CET1, 2)
    cet1        = round(gross_cet1 - deductions, 2)

    # TODO: the AT1 haircut here is a rough proxy — need to verify against
    # actual instrument terms once we get the treasury team's issuance schedule.
    # Preferred shares and LRCNs have different haircut treatments under CAR Ch.2.
    at1  = round(cet1 * _AT1_TO_CET1 * 0.85, 2)   # 0.85 = 15% regulatory haircut

    tier2_instruments = round(cet1 * _TIER2_TO_CET1, 2)

    # general provisions eligible as Tier 2 up to 1.25% of credit RWA
    # the cap is applied in capital_ratios() once we have RWA
    general_prov = round(total_provisions, 2)

    tier1 = round(cet1 + at1, 2)

    return {
        "gross_cet1_cad":        gross_cet1,
        "regulatory_deductions": deductions,
        "cet1_cad":              cet1,
        "at1_cad":               at1,
        "tier2_instruments_cad": tier2_instruments,
        "general_provision_pool": general_prov,
        "tier1_cad":             tier1,
        "total_provisions_cad":  round(total_provisions, 2),
    }


def capital_ratios(capital: dict, rwa: dict) -> dict:
    """Compute CET1, Tier 1, and Total Capital ratios.

    The 1.25% × credit RWA cap on general provisions (CAR §61) is applied here.
    """
    total_rwa = rwa["total_rwa_cad"]
    credit_rwa = rwa["credit_rwa_cad"]

    if total_rwa <= 0:
        raise ValueError(f"total_rwa must be positive, got {total_rwa}")

    # cap general provisions at 1.25% of credit RWA
    prov_cap  = round(credit_rwa * 0.0125, 2)
    prov_tier2 = min(capital["general_provision_pool"], prov_cap)

    tier2 = round(capital["tier2_instruments_cad"] + prov_tier2, 2)
    total_cap = round(capital["tier1_cad"] + tier2, 2)

    cet1_r  = capital["cet1_cad"]  / total_rwa
    tier1_r = capital["tier1_cad"] / total_rwa
    total_r = total_cap            / total_rwa

    return {
        "cet1_capital_cad":   capital["cet1_cad"],
        "at1_capital_cad":    capital["at1_cad"],
        "tier1_capital_cad":  capital["tier1_cad"],
        "tier2_capital_cad":  tier2,
        "total_capital_cad":  total_cap,
        "total_rwa_cad":      total_rwa,
        "credit_rwa_cad":     credit_rwa,
        "market_rwa_cad":     rwa["market_rwa_cad"],
        "operational_rwa_cad": rwa["operational_rwa_cad"],
        "total_assets_cad":   rwa["total_assets_cad"],
        "general_provision_tier2_cad": prov_tier2,
        "general_provision_cap_cad":   prov_cap,
        # ratios as decimals
        "cet1_ratio":          round(cet1_r,  6),
        "tier1_ratio":         round(tier1_r, 6),
        "total_capital_ratio": round(total_r, 6),
        # compliance
        "cet1_meets_min":   bool(cet1_r  >= OSFI_MIN_CET1),
        "tier1_meets_min":  bool(tier1_r >= OSFI_MIN_TIER1),
        "total_meets_min":  bool(total_r >= OSFI_MIN_TOTAL_CAP),
        "all_mins_met":     bool(cet1_r  >= OSFI_MIN_CET1
                                 and tier1_r >= OSFI_MIN_TIER1
                                 and total_r >= OSFI_MIN_TOTAL_CAP),
        "cet1_headroom_bps": round((cet1_r - OSFI_MIN_CET1) * 10000, 1),
        "cet1_ccb_headroom_bps": round((cet1_r - (OSFI_MIN_CET1 + CCB)) * 10000, 1),
    }
