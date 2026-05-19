"""Day 16. Multi-sheet Excel writer for the IFRS 16 calculator.

Sheets in order:
  1. Summary             title, identifiers, headline figures, embedded charts
  2. Schedule            full amortisation schedule (1 row per period)
  3. P&L impact          year-by-year P&L (interest + depreciation)
  4. Balance sheet       year-by-year ROU + lease liability + current split
  5. Cash flow           year-by-year split of principal (financing) + interest (operating)
  6. Disclosure note     IFRS 16.51/53/58 disclosure figures + AI checklist
  7. Inputs              raw lease input echoed back
"""
from __future__ import annotations

import datetime as dt
import logging
import re
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

log = logging.getLogger(__name__)

INK_HEX = "0A0A0A"
PAPER_HEX = "FAFAF7"
SUBTOTAL_FILL = "F0EFEA"
TOTAL_FILL = "E1DFD6"
NEG_RED = "C8553D"


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (s or "untitled").lower()).strip("_")[:40]


def _ts() -> str:
    return dt.datetime.now().strftime("%Y%m%d-%H%M")


def _money_fmt(ccy: str) -> str:
    if ccy == "GBP":
        return '"GBP "#,##0.00;[Red]-"GBP "#,##0.00'
    if ccy == "USD":
        return '"USD "#,##0.00;[Red]-"USD "#,##0.00'
    if ccy == "EUR":
        return '"EUR "#,##0.00;[Red]-"EUR "#,##0.00'
    return '#,##0.00;[Red]-#,##0.00'


def _set_col_widths(ws, widths: list[tuple[int, float]]):
    for col, w in widths:
        ws.column_dimensions[get_column_letter(col)].width = w


def _header_row(ws, row: int, labels: list[str]):
    for i, lab in enumerate(labels, start=1):
        c = ws.cell(row=row, column=i, value=lab)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=INK_HEX)
        c.alignment = Alignment(horizontal="left", vertical="center")


def _double_underline(cell):
    cell.border = Border(
        bottom=Side(style="double", color=INK_HEX),
    )


# ----------------------------------------------------------------------
# Sheets
# ----------------------------------------------------------------------

def _sheet_summary(wb, result: dict, chart_paths):
    ws = wb.create_sheet("Summary")
    lease = result.get("lease", {})
    h = result.get("headline", {})
    ccy = lease.get("currency", "GBP")
    money = _money_fmt(ccy)

    ws["A1"] = "IFRS 16 Lease Calculator"
    ws["A1"].font = Font(bold=True, size=18, color=INK_HEX)
    ws["A2"] = (f"Lease: {lease.get('name', '')}  /  ID: {lease.get('lease_id', '')}")
    ws["A2"].font = Font(italic=True, color="6E6E6E")
    ws["A3"] = f"Generated {dt.datetime.now().strftime('%Y-%m-%d %H:%M')}"
    ws["A3"].font = Font(italic=True, color="6E6E6E")

    rows = [
        ("Commencement date",       lease.get("commencement_date")),
        ("Lease term (months)",     lease.get("lease_term_months")),
        ("Payment amount",          lease.get("payment_amount")),
        ("Payment frequency",       lease.get("payment_frequency")),
        ("Payment timing",          lease.get("payment_timing")),
        ("Incremental borrowing rate (annual)", lease.get("incremental_borrowing_rate")),
        ("", ""),
        ("Lease liability at commencement",  h.get("liability_at_commencement")),
        ("ROU asset at commencement",        h.get("rou_asset_at_commencement")),
        ("Total payments over term",         h.get("total_payments")),
        ("Total interest expense",           h.get("total_interest")),
        ("Total depreciation",               h.get("total_depreciation")),
        ("Total P&L impact",                 h.get("total_pl_impact")),
        ("", ""),
        ("Year-1 interest",                  h.get("year_1_interest")),
        ("Year-1 depreciation",              h.get("year_1_depreciation")),
        ("Year-1 P&L impact",                h.get("year_1_pl_impact")),
    ]
    pct_format = "0.000%"
    for i, (k, v) in enumerate(rows, start=5):
        ws.cell(row=i, column=1, value=k).font = Font(bold=True)
        c = ws.cell(row=i, column=2, value=v)
        if isinstance(v, (int, float)) and k != "Lease term (months)":
            if k.startswith("Incremental borrowing"):
                c.number_format = pct_format
            else:
                c.number_format = money

    # AI headline
    ws.cell(row=24, column=1, value="AI headline").font = Font(bold=True, size=12)
    ws.cell(row=25, column=1, value=result.get("explainer", {}).get("headline", "")) \
        .alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[25].height = 50

    # Embed charts
    if chart_paths:
        anchor_row = 28
        for name, p in chart_paths.items():
            if p and Path(p).is_file():
                try:
                    with open(p, "rb") as f:
                        img_bytes = BytesIO(f.read())
                    img = XLImage(img_bytes)
                    img.width = 580
                    img.height = 230
                    ws.add_image(img, f"A{anchor_row}")
                    anchor_row += 13
                except Exception:
                    log.exception("could not embed %s", name)

    _set_col_widths(ws, [(1, 38), (2, 22)])


def _sheet_schedule(wb, result: dict):
    ws = wb.create_sheet("Schedule")
    rows = result.get("schedule", [])
    ccy = result.get("lease", {}).get("currency", "GBP")
    money = _money_fmt(ccy)

    headers = [
        "Period", "End date",
        "Opening liability", "Payment", "Interest", "Principal",
        "Closing liability", "Depreciation", "P&L impact",
        "ROU net", "Cum interest", "Cum principal", "Cum depreciation",
    ]
    _header_row(ws, 1, headers)
    for i, r in enumerate(rows, start=2):
        ws.cell(row=i, column=1, value=r.get("period"))
        ws.cell(row=i, column=2, value=r.get("period_end_date"))
        for col, key in [
            (3, "opening_liability"),
            (4, "payment"),
            (5, "interest"),
            (6, "principal"),
            (7, "closing_liability"),
            (8, "depreciation"),
            (9, "pl_impact"),
            (10, "rou_net"),
            (11, "cumulative_interest"),
            (12, "cumulative_principal"),
            (13, "cumulative_depreciation"),
        ]:
            c = ws.cell(row=i, column=col, value=r.get(key))
            c.number_format = money

    if rows:
        ws.auto_filter.ref = f"A1:M{1 + len(rows)}"
    _set_col_widths(ws, [(1, 7), (2, 12), (3, 16), (4, 12), (5, 12), (6, 13),
                         (7, 16), (8, 13), (9, 13), (10, 13),
                         (11, 14), (12, 14), (13, 16)])


def _sheet_pl(wb, result: dict):
    ws = wb.create_sheet("P&L impact")
    years = result.get("years", [])
    ccy = result.get("lease", {}).get("currency", "GBP")
    money = _money_fmt(ccy)

    headers = ["Fiscal year", "Interest", "Depreciation", "P&L impact"]
    _header_row(ws, 1, headers)
    total_int = 0.0
    total_dep = 0.0
    total_pl = 0.0
    for i, y in enumerate(years, start=2):
        ws.cell(row=i, column=1, value=y.get("fiscal_year"))
        ws.cell(row=i, column=2, value=y.get("interest")).number_format = money
        ws.cell(row=i, column=3, value=y.get("depreciation")).number_format = money
        ws.cell(row=i, column=4, value=y.get("pl_impact")).number_format = money
        total_int += y.get("interest", 0) or 0
        total_dep += y.get("depreciation", 0) or 0
        total_pl += y.get("pl_impact", 0) or 0

    last = 2 + len(years)
    ws.cell(row=last, column=1, value="Total").font = Font(bold=True)
    for col, val in [(2, total_int), (3, total_dep), (4, total_pl)]:
        c = ws.cell(row=last, column=col, value=val)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor=TOTAL_FILL)
        c.number_format = money
        _double_underline(c)

    _set_col_widths(ws, [(1, 12), (2, 14), (3, 14), (4, 14)])


def _sheet_bs(wb, result: dict):
    ws = wb.create_sheet("Balance sheet")
    years = result.get("years", [])
    ccy = result.get("lease", {}).get("currency", "GBP")
    money = _money_fmt(ccy)

    headers = ["Fiscal year", "ROU asset (net)", "Lease liability",
               "  of which current", "  of which non-current"]
    _header_row(ws, 1, headers)
    for i, y in enumerate(years, start=2):
        ws.cell(row=i, column=1, value=y.get("fiscal_year"))
        ws.cell(row=i, column=2, value=y.get("rou_net_year_end")).number_format = money
        ws.cell(row=i, column=3, value=y.get("closing_liability")).number_format = money
        ws.cell(row=i, column=4, value=y.get("current_liability")).number_format = money
        ws.cell(row=i, column=5, value=y.get("non_current_liability")).number_format = money

    _set_col_widths(ws, [(1, 12), (2, 17), (3, 17), (4, 21), (5, 23)])


def _sheet_cf(wb, result: dict):
    ws = wb.create_sheet("Cash flow")
    years = result.get("years", [])
    ccy = result.get("lease", {}).get("currency", "GBP")
    money = _money_fmt(ccy)

    ws["A1"] = "Cash flow split (IFRS 16 default treatment)"
    ws["A1"].font = Font(bold=True, size=12)
    ws["A2"] = "Principal portion -> financing activities."
    ws["A2"].font = Font(italic=True, color="6E6E6E")
    ws["A3"] = "Interest portion -> operating activities (allowed under IAS 7)."
    ws["A3"].font = Font(italic=True, color="6E6E6E")

    headers = ["Fiscal year", "Total cash outflow",
               "Operating (interest)", "Financing (principal)"]
    _header_row(ws, 5, headers)
    total_cash = 0.0
    total_op = 0.0
    total_fin = 0.0
    for i, y in enumerate(years, start=6):
        cash = (y.get("interest", 0) or 0) + (y.get("principal", 0) or 0)
        ws.cell(row=i, column=1, value=y.get("fiscal_year"))
        ws.cell(row=i, column=2, value=cash).number_format = money
        ws.cell(row=i, column=3, value=y.get("interest")).number_format = money
        ws.cell(row=i, column=4, value=y.get("principal")).number_format = money
        total_cash += cash
        total_op += y.get("interest", 0) or 0
        total_fin += y.get("principal", 0) or 0

    last = 6 + len(years)
    ws.cell(row=last, column=1, value="Total").font = Font(bold=True)
    for col, val in [(2, total_cash), (3, total_op), (4, total_fin)]:
        c = ws.cell(row=last, column=col, value=val)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor=TOTAL_FILL)
        c.number_format = money
        _double_underline(c)

    _set_col_widths(ws, [(1, 12), (2, 19), (3, 22), (4, 22)])


def _sheet_disclosure(wb, result: dict):
    ws = wb.create_sheet("Disclosure note")
    h = result.get("headline", {})
    bands = result.get("maturity_bands", [])
    explainer = result.get("explainer", {}) or {}
    ccy = result.get("lease", {}).get("currency", "GBP")
    money = _money_fmt(ccy)

    ws["A1"] = "IFRS 16 disclosure values"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = "(paragraph references in column C)"
    ws["A2"].font = Font(italic=True, color="6E6E6E")

    disclosure_rows = [
        ("Interest expense on lease liabilities (full term)", h.get("total_interest"), "IFRS 16.53(b)"),
        ("Depreciation charge on ROU assets (full term)",     h.get("total_depreciation"), "IFRS 16.53(a)"),
        ("Total cash outflow for the lease (full term)",      h.get("total_payments"), "IFRS 16.53(g)"),
        ("Carrying value of ROU asset at commencement",       h.get("rou_asset_at_commencement"), "IFRS 16.53"),
        ("Lease liability at commencement",                   h.get("liability_at_commencement"), "IFRS 16.26"),
    ]
    _header_row(ws, 4, ["Disclosure", "Amount", "IFRS 16 ref"])
    for i, (lab, val, ref) in enumerate(disclosure_rows, start=5):
        ws.cell(row=i, column=1, value=lab)
        c = ws.cell(row=i, column=2, value=val)
        c.number_format = money
        ws.cell(row=i, column=3, value=ref).font = Font(italic=True, color="6E6E6E")

    row = 5 + len(disclosure_rows) + 2
    ws.cell(row=row, column=1, value="Maturity analysis of lease liabilities (undiscounted)") \
        .font = Font(bold=True, size=12)
    row += 1
    ws.cell(row=row, column=3, value="IFRS 16.58").font = Font(italic=True, color="6E6E6E")
    row += 1
    _header_row(ws, row, ["Band", "Years", "Undiscounted payments"])
    row += 1
    for b in bands:
        ws.cell(row=row, column=1, value=b.get("label").replace("_", " "))
        years = f"{b.get('min_year')}-{b.get('max_year')}" if b.get('max_year') is not None else f">{b.get('min_year')}"
        ws.cell(row=row, column=2, value=years)
        ws.cell(row=row, column=3, value=b.get("amount")).number_format = money
        row += 1

    # AI checklist
    row += 2
    ws.cell(row=row, column=1, value="AI disclosure checklist").font = Font(bold=True, size=12)
    row += 1
    for item in (explainer.get("disclosure_checklist") or []):
        ws.cell(row=row, column=1, value=f"  - {item}")
        row += 1

    _set_col_widths(ws, [(1, 60), (2, 22), (3, 18)])


def _sheet_inputs(wb, result: dict):
    ws = wb.create_sheet("Inputs")
    lease = result.get("lease", {})
    ws["A1"] = "Lease input echo"
    ws["A1"].font = Font(bold=True, size=12)
    for i, (k, v) in enumerate(lease.items(), start=3):
        if k == "_derived":
            continue
        ws.cell(row=i, column=1, value=k).font = Font(bold=True)
        ws.cell(row=i, column=2, value=str(v) if v is not None else "")
    _set_col_widths(ws, [(1, 28), (2, 60)])


def write_workbook(
    result: dict, out_dir: Path,
    *, chart_paths: dict[str, Path] | None = None,
) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    wb.remove(wb.active)

    _sheet_summary(wb, result, chart_paths)
    _sheet_schedule(wb, result)
    _sheet_pl(wb, result)
    _sheet_bs(wb, result)
    _sheet_cf(wb, result)
    _sheet_disclosure(wb, result)
    _sheet_inputs(wb, result)

    lease = result.get("lease", {})
    company = _slug(lease.get("name", "untitled"))
    rid = result.get("run_id", "norun")
    out_path = out_dir / f"ifrs16_{company}_{rid}_{_ts()}.xlsx"
    wb.save(out_path)
    return out_path
