from pathlib import Path

# update this before each monthly run
REPORTING_MONTH = "2024-06-30"

ROOT = Path(__file__).parent
DATA_RAW = ROOT / "data" / "raw"
DATA_REF  = ROOT / "data" / "reference"
REPORTS   = ROOT / "reports"

# OSFI CAR Chapter 2 minimums — Q4 2023
OSFI_MIN_CET1        = 0.045
OSFI_MIN_TIER1       = 0.060
OSFI_MIN_TOTAL_CAP   = 0.080
CCB                  = 0.025   # Capital Conservation Buffer (CET1 + CCB = 7.0%)

# Northern Shield Bank — fictional Schedule I bank sized roughly like CWB
BANK_NAME     = "Northern Shield Bank"
TOTAL_ASSETS  = 185_000   # CAD millions; adjust if regenerating data
