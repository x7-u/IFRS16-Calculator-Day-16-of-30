"""Day 16. Flat CSV writers for the IFRS 16 calculator."""
from __future__ import annotations

import csv
from pathlib import Path


def _safe_str(v) -> str:
    if v is None:
        return ""
    s = str(v)
    if s[:1] in ("=", "+", "-", "@"):
        return "'" + s
    return s


def write_schedule_csv(result_dict: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = result_dict.get("run_id", "norun")
    out_path = out_dir / f"ifrs16_schedule_{rid}.csv"
    cols = [
        "period", "period_end_date", "opening_liability", "payment",
        "interest", "principal", "closing_liability", "depreciation",
        "pl_impact", "rou_net",
        "cumulative_interest", "cumulative_principal", "cumulative_depreciation",
    ]
    rows = result_dict.get("schedule", [])
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([_safe_str(r.get(c)) for c in cols])
    return out_path


def write_year_impact_csv(result_dict: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = result_dict.get("run_id", "norun")
    out_path = out_dir / f"ifrs16_year_impact_{rid}.csv"
    cols = [
        "fiscal_year", "period_start_date", "period_end_date",
        "payments", "interest", "principal", "depreciation",
        "pl_impact", "closing_liability", "rou_net_year_end",
        "current_liability", "non_current_liability",
    ]
    rows = result_dict.get("years", [])
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([_safe_str(r.get(c)) for c in cols])
    return out_path


def write_maturity_csv(result_dict: dict, out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rid = result_dict.get("run_id", "norun")
    out_path = out_dir / f"ifrs16_maturity_{rid}.csv"
    cols = ["label", "min_year", "max_year", "amount"]
    rows = result_dict.get("maturity_bands", [])
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            w.writerow([_safe_str(r.get(c)) for c in cols])
    return out_path
