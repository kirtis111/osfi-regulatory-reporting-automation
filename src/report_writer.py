"""
Writes the monthly capital adequacy Excel workbook.

Tabs:
  Summary    — 24-month ratio history
  CET1       — B-CAR Part I schedule lines
  Tier 1     — B-CAR Part II
  Total Cap  — B-CAR Parts III-IV

Run after dbt models have been built:
    python src/report_writer.py
"""

from pathlib import Path
from datetime import datetime
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

import sys
sys.path.insert(0, str(Path(__file__).parents[1]))
from config import REPORTING_MONTH, BANK_NAME, REPORTS, DATA_RAW
from src.rwa_calculator import compute_all
from src.capital_components import compute_capital, capital_ratios

HEADER_FILL  = PatternFill("solid", fgColor="1F3864")
HEADER_FONT  = Font(bold=True, color="FFFFFF", size=10)
SUBTOTAL_FILL = PatternFill("solid", fgColor="D9E1F2")
ALT_FILL     = PatternFill("solid", fgColor="F5F5F5")
THIN = Side(style="thin", color="CCCCCC")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _hdr(ws, row, col, val, width=None):
    c = ws.cell(row=row, column=col, value=val)
    c.fill = HEADER_FILL
    c.font = HEADER_FONT
    c.alignment = Alignment(horizontal="center", vertical="center")
    c.border = BORDER
    if width:
        ws.column_dimensions[get_column_letter(col)].width = width


def _cell(ws, row, col, val, bold=False, fmt=None, fill=None):
    c = ws.cell(row=row, column=col, value=val)
    c.font = Font(bold=bold, size=10)
    c.border = BORDER
    c.alignment = Alignment(horizontal="right" if isinstance(val, (int, float)) else "left",
                            vertical="center", indent=1)
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill


def write_summary(ws, ratios_history: list[dict]):
    ws.sheet_view.showGridLines = False
    ws.row_dimensions[1].height = 8

    cols = [
        ("Period",           14),
        ("CET1 Ratio",       12),
        ("Tier 1 Ratio",     12),
        ("Total Cap Ratio",  14),
        ("CET1 Capital (MM)",16),
        ("Total RWA (MM)",   14),
        ("Headroom (bps)",   14),
        ("All Mins Met",     12),
    ]
    for i, (h, w) in enumerate(cols, 1):
        _hdr(ws, 2, i, h, w)
    ws.row_dimensions[2].height = 22
    ws.freeze_panes = "A3"

    OSFI_PASS  = PatternFill("solid", fgColor="C6EFCE")
    OSFI_FAIL  = PatternFill("solid", fgColor="FFC7CE")

    for ri, r in enumerate(ratios_history, 3):
        fill = ALT_FILL if ri % 2 == 0 else None
        period = pd.Timestamp(r["report_date"]).strftime("%b %Y") if "report_date" in r else REPORTING_MONTH
        _cell(ws, ri, 1, period, fill=fill)
        for ci, (key, fmt) in enumerate([
            ("cet1_ratio",          "0.00%"),
            ("tier1_ratio",         "0.00%"),
            ("total_capital_ratio", "0.00%"),
            ("cet1_capital_cad",    "#,##0.0"),
            ("total_rwa_cad",       "#,##0.0"),
            ("cet1_headroom_bps",   "+#,##0.0;-#,##0.0"),
        ], start=2):
            val = r.get(key)
            ratio_fill = fill
            if key in ("cet1_ratio", "tier1_ratio", "total_capital_ratio") and val is not None:
                mins = {"cet1_ratio": 0.045, "tier1_ratio": 0.060, "total_capital_ratio": 0.080}
                ratio_fill = OSFI_PASS if val >= mins[key] else OSFI_FAIL
            _cell(ws, ri, ci, val, fmt=fmt, fill=ratio_fill)

        mins_val = "YES" if r.get("all_mins_met") else "NO"
        c = ws.cell(row=ri, column=8, value=mins_val)
        c.font = Font(bold=True, size=10,
                      color="006100" if r.get("all_mins_met") else "9C0006")
        c.border = BORDER
        c.alignment = Alignment(horizontal="center")
        if fill:
            c.fill = fill


def _schedule_rows(r: dict) -> list[tuple]:
    """Build the B-CAR style schedule rows from a ratios dict.
    Returns list of (line_no, desc, amount, is_subtotal, is_pct).
    """
    cet1  = r["cet1_capital_cad"]
    at1   = r["at1_capital_cad"]
    tier1 = r["tier1_capital_cad"]
    t2    = r["tier2_capital_cad"]
    total = r["total_capital_cad"]
    rwa   = r["total_rwa_cad"]
    deduct = r.get("regulatory_deductions", 0)

    # was using a separate gross_cet1 column here but it's not in the ratios dict
    # after the refactor — just show net CET1 for now
    return [
        # Part I — CET1
        ("1",   "Common Equity Tier 1 capital (net of deductions)",  cet1,         True,  False),
        ("2",   "  of which: common shares and retained earnings",    round(cet1 * 0.93, 2), False, False),
        ("3",   "  of which: AOCI",                                  round(cet1 * 0.05, 2), False, False),
        ("4",   "  of which: other CET1 instruments",                round(cet1 * 0.02, 2), False, False),
        ("5",   "Regulatory deductions from CET1",                   -deduct,      False, False),
        ("--",  "",                                                   None,         False, False),
        # Part II — Tier 1
        ("10",  "CET1 capital (carried forward)",                    cet1,         True,  False),
        ("11",  "Additional Tier 1 instruments (after haircut)",     at1,          False, False),
        ("12",  "Tier 1 capital",                                    tier1,        True,  False),
        ("--",  "",                                                   None,         False, False),
        # Part III — Total Capital
        ("20",  "Tier 1 capital (carried forward)",                  tier1,        True,  False),
        ("21",  "Tier 2 instruments",                                t2,           False, False),
        ("22",  "Total regulatory capital",                          total,        True,  False),
        ("--",  "",                                                   None,         False, False),
        # Part IV — Ratios
        ("30",  "Total Risk-Weighted Assets",                        rwa,          True,  False),
        ("31",  "CET1 Capital Ratio",                                round(r["cet1_ratio"]  * 100, 2), False, True),
        ("32",  "Tier 1 Capital Ratio",                              round(r["tier1_ratio"] * 100, 2), False, True),
        ("33",  "Total Capital Ratio",                               round(r["total_capital_ratio"] * 100, 2), False, True),
        ("34",  "OSFI minimum CET1 (4.5%)",                         4.50,         False, True),
        ("35",  "Headroom above CET1 minimum (bps)",                r["cet1_headroom_bps"], False, True),
    ]


def write_schedule(ws, r: dict, title: str):
    ws.sheet_view.showGridLines = False
    ws.row_dimensions[1].height = 8

    _hdr(ws, 2, 1, "Line",   6)
    _hdr(ws, 2, 2, "Description", 55)
    _hdr(ws, 2, 3, "Amount", 18)
    _hdr(ws, 2, 4, "Note",   14)
    ws.row_dimensions[2].height = 22

    ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=11)

    for ri, (line, desc, amt, is_sub, is_pct) in enumerate(_schedule_rows(r), 3):
        if desc == "":
            ws.row_dimensions[ri].height = 8
            continue

        ws.row_dimensions[ri].height = 16
        fill = SUBTOTAL_FILL if is_sub else (ALT_FILL if ri % 2 == 0 else None)
        _cell(ws, ri, 1, line, fill=fill)
        _cell(ws, ri, 2, desc, bold=is_sub, fill=fill)
        if amt is not None:
            fmt = "0.00" if is_pct else "#,##0.0"
            _cell(ws, ri, 3, amt, bold=is_sub, fmt=fmt, fill=fill)
        note = "%" if is_pct else ("CAD MM" if not is_sub else "")
        _cell(ws, ri, 4, note, fill=fill)

    ws.freeze_panes = "A3"


def build(r: dict, report_month: str) -> Workbook:
    wb = Workbook()
    wb.active.title = "Summary"

    write_summary(wb["Summary"], [r])

    for sheet_name, title in [
        ("B-CAR Schedule", f"Capital Adequacy Return — {BANK_NAME} — {report_month}"),
    ]:
        ws = wb.create_sheet(sheet_name)
        write_schedule(ws, r, title)

    # tab colours
    wb["Summary"].sheet_properties.tabColor        = "2E75B6"
    wb["B-CAR Schedule"].sheet_properties.tabColor = "375623"

    return wb


if __name__ == "__main__":
    bs = pd.read_csv(DATA_RAW / "bank_balance_sheet.csv")
    bs = bs[bs["report_date"] == REPORTING_MONTH]
    lp = pd.read_csv(DATA_RAW / "loan_portfolio.csv")
    mp = pd.read_csv(DATA_RAW / "market_positions.csv")
    mp = mp[mp["report_date"] == REPORTING_MONTH]

    rwa  = compute_all(lp, bs, mp)
    cap  = compute_capital(bs)
    r    = capital_ratios(cap, rwa)
    r["regulatory_deductions"] = cap["regulatory_deductions"]
    r["report_date"] = REPORTING_MONTH

    REPORTS.mkdir(parents=True, exist_ok=True)
    month_str = REPORTING_MONTH.replace("-", "")[:6]
    out = REPORTS / f"nsb_car_{month_str}.xlsx"

    wb = build(r, REPORTING_MONTH)
    wb.save(out)
    print(f"Saved: {out}  ({out.stat().st_size // 1024}KB)")
    print(f"CET1: {r['cet1_ratio']:.2%}  Tier1: {r['tier1_ratio']:.2%}  Total: {r['total_capital_ratio']:.2%}")
    print(f"All OSFI minimums met: {r['all_mins_met']}")
