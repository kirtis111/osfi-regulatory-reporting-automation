"""
Generates synthetic source data for Northern Shield Bank.
Run once to seed data/raw/, then check in the CSVs.

Capital structure calibrated to ~13% CET1 — roughly CWB scale.
"""

import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

import sys
sys.path.insert(0, str(Path(__file__).parents[1]))
from config import DATA_RAW, TOTAL_ASSETS, REPORTING_MONTH

SEED = 42
np.random.seed(SEED)
random.seed(SEED)

N_MONTHS  = 24
END_MONTH = REPORTING_MONTH   # "2024-06-30"

ASSET_WEIGHTS = {
    "residential_mortgage":   0.43,
    "commercial_real_estate": 0.13,
    "corporate":              0.19,
    "retail_consumer":        0.11,
    "sovereign":              0.08,
    "financial_institution":  0.04,
    "equity":                 0.01,
    "other":                  0.01,
}

SEGMENTS = {
    "residential_mortgage":   "retail",
    "commercial_real_estate": "commercial",
    "corporate":              "commercial",
    "retail_consumer":        "retail",
    "sovereign":              "sovereign",
    "financial_institution":  "commercial",
    "equity":                 "commercial",
    "other":                  "commercial",
}

BASE_PROV_RATES = {
    "residential_mortgage":   0.003,
    "commercial_real_estate": 0.012,
    "corporate":              0.009,
    "retail_consumer":        0.018,
    "sovereign":              0.0001,
    "financial_institution":  0.0015,
    "equity":                 0.020,
    "other":                  0.005,
}


def month_ends(n, end):
    end_dt = date.fromisoformat(end[:7] + "-01")
    dates = []
    for i in range(n - 1, -1, -1):
        d = end_dt - relativedelta(months=i)
        last = (d + relativedelta(months=1)) - timedelta(days=1)
        dates.append(last)
    return dates


def balance_sheet(dates):
    rows = []
    n = len(dates)
    for idx, dt in enumerate(dates):
        growth = (1 + 0.045 / 12) ** idx
        stress = 1 + (idx / n) * 0.15
        for ac, wt in ASSET_WEIGHTS.items():
            gross = round(TOTAL_ASSETS * wt * growth * np.random.normal(1.0, 0.008), 2)
            prov  = round(gross * BASE_PROV_RATES[ac] * stress * np.random.normal(1.0, 0.05), 2)
            prov  = max(prov, 0.0)
            rows.append({
                "report_date":        dt.isoformat(),
                "asset_class":        ac,
                "gross_exposure_cad": gross,
                "provision_amount":   prov,
                "book_value_cad":     round(gross - prov, 2),
                "segment":            SEGMENTS[ac],
            })
    return pd.DataFrame(rows)


# PD band params per asset class: list of (mean, std, weight)
PD_PARAMS = {
    "residential_mortgage":   [(0.003, 0.002, 0.70), (0.012, 0.005, 0.25), (0.045, 0.015, 0.05)],
    "commercial_real_estate": [(0.008, 0.004, 0.55), (0.025, 0.010, 0.35), (0.090, 0.030, 0.10)],
    "corporate":              [(0.006, 0.003, 0.50), (0.022, 0.012, 0.38), (0.110, 0.050, 0.12)],
    "retail_consumer":        [(0.012, 0.006, 0.60), (0.045, 0.020, 0.30), (0.150, 0.060, 0.10)],
    "financial_institution":  [(0.002, 0.001, 0.85), (0.010, 0.005, 0.15)],
}

LOAN_COUNTS = {
    "residential_mortgage":   420,
    "commercial_real_estate": 220,
    "corporate":              280,
    "retail_consumer":        220,
    "financial_institution":  60,
}

LOAN_SIZE = {   # (mean, std) in CAD millions
    "residential_mortgage":   (0.48, 0.30),
    "commercial_real_estate": (12.5, 9.0),
    "corporate":              (22.0, 18.0),
    "retail_consumer":        (0.065, 0.040),
    "financial_institution":  (180.0, 90.0),
}

LGD_PARAMS = {
    "residential_mortgage":   (0.15, 0.05),
    "commercial_real_estate": (0.35, 0.10),
    "corporate":              (0.40, 0.12),
    "retail_consumer":        (0.65, 0.15),
    "financial_institution":  (0.45, 0.10),
}

COLLATERAL = {
    "residential_mortgage":   ["residential_property"],
    "commercial_real_estate": ["commercial_property", "residential_property"],
    "corporate":              ["unsecured", "commercial_property", "cash_collateral", "other_assets"],
    "retail_consumer":        ["unsecured", "vehicle", "cash_collateral"],
    "financial_institution":  ["unsecured", "cash_collateral"],
}

CPARTY = {
    "residential_mortgage":   "retail",
    "commercial_real_estate": "corporate",
    "corporate":              "corporate",
    "retail_consumer":        "retail",
    "financial_institution":  "financial_institution",
}


def _sample_pd(ac):
    bands = PD_PARAMS[ac]
    weights = [b[2] for b in bands]
    m, s, _ = random.choices(bands, weights=weights)[0]
    return float(np.clip(np.random.normal(m, s), 0.0005, 0.50))


def _dates():
    today = date(2024, 6, 30)
    orig = today - timedelta(days=random.randint(30, 365 * 7))
    tenor = random.choices([1,2,3,5,7,10,15,20,25],
                           weights=[5,8,12,20,18,16,10,6,5])[0]
    return orig, orig + relativedelta(years=tenor)


def loan_portfolio():
    rows = []
    seq = 1
    for ac, n in LOAN_COUNTS.items():
        mu, sd = LOAN_SIZE[ac]
        lgd_mu, lgd_sd = LGD_PARAMS[ac]
        for _ in range(n):
            lid = f"NSB-{ac[:3].upper()}-{seq:06d}"
            seq += 1
            bal = max(np.random.normal(mu, sd), mu * 0.05)
            orig, mat = _dates()
            rows.append({
                "loan_id":                 lid,
                "asset_class":             ac,
                "counterparty_type":       CPARTY[ac],
                "origination_date":        orig.isoformat(),
                "maturity_date":           mat.isoformat(),
                "outstanding_balance_cad": round(bal, 4),
                "pd_band":                 round(_sample_pd(ac), 6),
                "lgd_estimate":            round(float(np.clip(np.random.normal(lgd_mu, lgd_sd), 0.05, 0.95)), 4),
                "collateral_type":         random.choice(COLLATERAL[ac]),
            })
    return pd.DataFrame(rows).sample(frac=1, random_state=SEED).reset_index(drop=True)


INSTR_TYPES = [
    "government_bond", "provincial_bond", "corporate_bond",
    "equity_security", "fx_forward", "interest_rate_swap",
    "credit_default_swap", "mortgage_backed_security",
]

INSTR_AC = {
    "government_bond":         "sovereign",
    "provincial_bond":         "sovereign",
    "corporate_bond":          "corporate",
    "equity_security":         "equity",
    "fx_forward":              "other",
    "interest_rate_swap":      "other",
    "credit_default_swap":     "corporate",
    "mortgage_backed_security":"residential_mortgage",
}

INSTR_PARAMS = {
    "government_bond":         (50, 500,   0.95, 1.05, 1.0),
    "provincial_bond":         (25, 350,   0.94, 1.04, 1.0),
    "corporate_bond":          (10, 150,   0.88, 1.02, 1.0),
    "equity_security":         (5,  80,    0.70, 1.40, None),   # delta sampled separately
    "fx_forward":              (25, 400,  -0.03, 0.03, None),
    "interest_rate_swap":      (100,1200, -0.04, 0.04, None),
    "credit_default_swap":     (20, 200,  -0.05, 0.05, None),
    "mortgage_backed_security":(30, 250,   0.92, 1.03, 1.0),
}

INSTR_COUNT = {k: 50 for k in INSTR_TYPES}
INSTR_COUNT["government_bond"]  = 55
INSTR_COUNT["corporate_bond"]   = 80


def market_positions(dates):
    rows = []
    seq = 1
    for dt in dates:
        for instr, n in INSTR_COUNT.items():
            n_lo, n_hi, m_lo, m_hi, fixed_delta = INSTR_PARAMS[instr]
            for _ in range(n):
                pid = f"TBK-{instr[:3].upper()}-{seq:07d}"
                seq += 1
                notional = round(np.random.uniform(n_lo, n_hi), 3)
                mtm_ratio = np.random.uniform(m_lo, m_hi)
                delta = fixed_delta
                if instr == "equity_security":
                    delta = round(float(np.random.uniform(0.85, 1.0)), 4)
                rows.append({
                    "position_id":        pid,
                    "report_date":        dt.isoformat(),
                    "instrument_type":    instr,
                    "asset_class":        INSTR_AC[instr],
                    "notional_cad":       notional,
                    "mark_to_market_cad": round(notional * mtm_ratio, 3),
                    "delta":              delta,
                })
    return pd.DataFrame(rows)


if __name__ == "__main__":
    DATA_RAW.mkdir(parents=True, exist_ok=True)
    dates = month_ends(N_MONTHS, END_MONTH)

    print(f"Generating {N_MONTHS} months ending {dates[-1]} ...")

    bs = balance_sheet(dates)
    bs.to_csv(DATA_RAW / "bank_balance_sheet.csv", index=False)
    print(f"  balance sheet:    {len(bs)} rows")

    lp = loan_portfolio()
    lp.to_csv(DATA_RAW / "loan_portfolio.csv", index=False)
    print(f"  loan portfolio:   {len(lp)} rows")

    mp = market_positions(dates)
    mp.to_csv(DATA_RAW / "market_positions.csv", index=False)
    print(f"  market positions: {len(mp)} rows")
