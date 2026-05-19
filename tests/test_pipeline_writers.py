"""Day 16. End-to-end pipeline + writer tests."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from csv_writer import (
    write_maturity_csv,
    write_schedule_csv,
    write_year_impact_csv,
)
from excel_writer import write_workbook
from openpyxl import load_workbook
from pipeline import analyse

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.fixture(params=["office", "warehouse", "van", "retail"])
def sample_id(request) -> str:
    return request.param


def _load(sid: str) -> dict:
    return json.loads((SAMPLE_DIR / f"sample_{sid}.json").read_text(encoding="utf-8"))


def test_pipeline_runs_each_sample(sample_id):
    res = analyse(_load(sample_id), skip_ai=True, render_charts=False)
    assert res.run_id
    assert res.result.liability_at_commencement > 0


def test_pipeline_with_charts():
    analyse(_load("office"), skip_ai=True, render_charts=True, run_id="testchart16")
    chart_root = Path(__file__).resolve().parent.parent / "outputs" / "charts" / "testchart16"
    for name in ("balances.png", "impact.png", "cumulative.png", "maturity.png"):
        f = chart_root / name
        assert f.is_file(), f"missing {name}"
        assert f.stat().st_size > 200


def test_skip_ai_uses_fallback():
    res = analyse(_load("van"), skip_ai=True, render_charts=False)
    assert res.explainer.source == "fallback"
    assert res.explainer.headline


def test_to_dict_round_trip():
    d = analyse(_load("warehouse"), skip_ai=True, render_charts=False).to_dict()
    for k in ("run_id", "lease", "headline", "schedule", "years",
              "maturity_bands", "explainer", "charts"):
        assert k in d


def test_workbook_seven_sheets(tmp_path):
    res = analyse(_load("office"), skip_ai=True, render_charts=False)
    out = write_workbook(res.to_dict(), tmp_path)
    wb = load_workbook(out)
    assert wb.sheetnames == [
        "Summary", "Schedule", "P&L impact", "Balance sheet",
        "Cash flow", "Disclosure note", "Inputs",
    ]


def test_schedule_csv_has_columns(tmp_path):
    res = analyse(_load("office"), skip_ai=True, render_charts=False)
    out = write_schedule_csv(res.to_dict(), tmp_path)
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    expected = ["period", "period_end_date", "opening_liability", "payment",
                "interest", "principal", "closing_liability", "depreciation",
                "pl_impact", "rou_net", "cumulative_interest",
                "cumulative_principal", "cumulative_depreciation"]
    assert rows[0] == expected


def test_year_impact_csv_round_trip(tmp_path):
    res = analyse(_load("retail"), skip_ai=True, render_charts=False)
    out = write_year_impact_csv(res.to_dict(), tmp_path)
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert "current_liability" in rows[0]


def test_maturity_csv_has_six_bands(tmp_path):
    res = analyse(_load("warehouse"), skip_ai=True, render_charts=False)
    out = write_maturity_csv(res.to_dict(), tmp_path)
    rows = list(csv.reader(out.read_text(encoding="utf-8-sig").splitlines()))
    assert len(rows) == 7   # header + 6 bands


def test_retail_sample_uses_annuity_due():
    res = analyse(_load("retail"), skip_ai=True, render_charts=False)
    assert res.lease.payment_timing == "start"


def test_van_useful_life_capped_at_term():
    # Van has useful_life=60m, term=48m -> depreciation must be over 48m
    res = analyse(_load("van"), skip_ai=True, render_charts=False)
    # Total depreciation should equal ROU at commencement (since useful life
    # is capped to the shorter of term + life)
    total_dep = sum(p.depreciation for p in res.result.schedule)
    assert abs(total_dep - res.result.rou_asset_at_commencement) < 0.05
