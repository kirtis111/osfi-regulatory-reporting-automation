# OSFI Regulatory Reporting — Northern Shield Bank

Automates the monthly OSFI capital adequacy return (CET1, Tier 1, Total Capital ratios) for a simulated Schedule I bank. Replaced a spreadsheet process that took about half a day to run manually and had two known bugs in the provision deduction logic.

Stack: Python, dbt, SQLite (local) / Postgres (prod), pandas, openpyxl.

---

## What it does

Reads balance sheet and loan portfolio data → computes risk-weighted assets under the Basel III Standardized Approach → derives capital ratios → writes a formatted Excel workbook in the OSFI B-CAR schedule format.

The dbt layer handles the transformation SQL. The Python scripts handle data generation, validation, and Excel output. `run_monthly.py` chains everything together.

---

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# generate the synthetic data (only needed once, or to regenerate)
python src/generate_data.py

# load the risk weight reference table and run all models
make run
```

For the Excel report:
```bash
python src/report_writer.py
# output goes to reports/nsb_car_YYYYMM.xlsx
```

---

## Running against a real database

Copy `dbt/profiles.yml` and update the `prod` target with your Postgres credentials. Then:

```bash
dbt run --target prod --vars '{"reporting_month": "2024-06-30"}'
```

The `dev` target uses SQLite so you can run everything locally without Postgres.

---

## Project layout

```
config.py              # REPORTING_MONTH and OSFI thresholds live here
run_monthly.py         # chains validate → dbt run → export
src/
  generate_data.py     # creates the synthetic CSVs in data/raw/
  rwa_calculator.py    # Basel III SA risk-weighted asset logic
  capital_components.py# CET1/AT1/Tier2 classification and deductions
  report_writer.py     # Excel workbook generation
validation/
  check_source_data.py # pre-run data quality assertions
notebooks/             # exploratory work, not executed in CI
data/
  raw/                 # balance sheet, loan portfolio, market positions
  reference/           # risk_weight_lookup.csv (hand-authored from CAR)
dbt/
  models/staging/      # type casts, derived flags
  models/intermediate/ # RWA and capital tier computation
  models/marts/        # final capital ratios table
  tests/               # CET1 floor check, RWA reconciliation
tests/
  test_rwa_calculations.py
```

---

## Gotchas

**The risk weight lookup is static.** `data/reference/risk_weight_lookup.csv` is hand-authored from OSFI CAR Chapters 3–5. If OSFI updates the weights (they do occasionally in the annual guideline refresh), this file needs updating before the next run. There's no automated check for that.

**Market risk is a proxy.** The trading book capital charge uses simplified instrument-level rates rather than the full FRTB SA sensitivity calculation. It overstates market risk by design. Good enough for the B-CAR approximation, not good enough for an actual FRTB submission.

**The AT1 haircut is rough.** `capital_components.py` applies a flat 15% haircut to AT1 instruments. In reality each issuance has its own regulatory haircut depending on remaining maturity, call features, etc. There's a TODO in the code about this.

**SQLite vs Postgres.** The dbt dev target uses SQLite for portability. A handful of SQL expressions (particularly the `LAG()` window in the mart model) behave slightly differently in SQLite. If you see NULLs in `mom_cet1_bps_change` locally, that's why — it works correctly in Postgres.

---

## OSFI references

- [CAR Guideline (OSFI)](https://www.osfi-bsif.gc.ca/en/guidance/guidance-library/capital-adequacy-requirements-car-2024)
- Basel III framework: BCBS June 2011 / December 2017 revision
