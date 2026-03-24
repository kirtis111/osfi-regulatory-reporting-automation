"""
Monthly pipeline runner. Chains together:
  1. source data validation
  2. dbt run (staging → intermediate → marts)
  3. dbt test
  4. Excel report export

Assumes dbt is installed in the active venv and profiles.yml is configured.
Update REPORTING_MONTH in config.py before running.
"""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from config import REPORTING_MONTH

DBT_DIR = Path(__file__).parent / "dbt"
DBT_VARS = f'{{"reporting_month": "{REPORTING_MONTH}"}}'


def run(cmd: list[str], cwd=None) -> None:
    print(f"\n$ {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd)
    if result.returncode != 0:
        print(f"ERROR: command failed (exit {result.returncode})")
        sys.exit(result.returncode)


if __name__ == "__main__":
    print(f"Running OSFI pipeline for {REPORTING_MONTH}")

    # step 1: validate source files
    run(["python3", "validation/check_source_data.py"])

    # step 2: dbt seed (risk weight lookup)
    run(["dbt", "seed", "--profiles-dir", "."], cwd=DBT_DIR)

    # step 3: dbt run — all models
    run(["dbt", "run", "--profiles-dir", ".", "--vars", DBT_VARS], cwd=DBT_DIR)

    # step 4: dbt test
    run(["dbt", "test", "--profiles-dir", ".", "--vars", DBT_VARS], cwd=DBT_DIR)

    # step 5: export Excel
    run(["python3", "src/report_writer.py"])

    print(f"\nDone. Report written to reports/nsb_car_{REPORTING_MONTH.replace('-','')[:6]}.xlsx")

    # TODO: email the risk team when this finishes
    # something like: send_email(to="risk-reporting@nsb.ca", subject=f"CAR report ready — {REPORTING_MONTH}")
    # need to confirm the SMTP relay with IT first
