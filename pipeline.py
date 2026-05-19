"""Day 16. Pipeline orchestrator for the IFRS 16 lease calculator."""
from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ai_explainer import ExplainerResult, explain
from chart import (
    render_balances,
    render_cumulative,
    render_impact,
    render_maturity,
)
from ifrs16_maths import IFRS16Result, compute
from lease_schema import LeaseInput, parse_lease

log = logging.getLogger(__name__)
HERE = Path(__file__).resolve().parent
CHART_ROOT = HERE / "outputs" / "charts"


@dataclass
class AnalysisResult:
    run_id: str
    elapsed_ms: int
    lease: LeaseInput
    result: IFRS16Result
    explainer: ExplainerResult
    charts: dict[str, str] = field(default_factory=dict)
    chart_paths: dict[str, Path] = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = self.result.to_dict()
        d.update({
            "run_id": self.run_id,
            "elapsed_ms": self.elapsed_ms,
            "explainer": self.explainer.to_dict(),
            "charts": dict(self.charts),
        })
        return d


def _build_run_id() -> str:
    return uuid.uuid4().hex[:12]


def _render_charts(rid: str, res_dict: dict) -> tuple[dict[str, str], dict[str, Path]]:
    chart_dir = CHART_ROOT / rid
    chart_dir.mkdir(parents=True, exist_ok=True)
    urls: dict[str, str] = {}
    paths: dict[str, Path] = {}
    ccy = res_dict["lease"]["currency"]
    years = res_dict["years"]
    term_years = res_dict["lease"]["lease_term_months"] / 12.0
    total_payments = res_dict["total_payments"]

    try:
        p = chart_dir / "balances.png"
        render_balances(years=years, out_path=p, currency=ccy)
        urls["balances"] = f"/api/charts/{rid}/balances.png"
        paths["balances"] = p
    except Exception:
        log.exception("balances render failed")
    try:
        p = chart_dir / "impact.png"
        render_impact(years=years, total_payments=total_payments,
                      term_years=term_years, out_path=p, currency=ccy)
        urls["impact"] = f"/api/charts/{rid}/impact.png"
        paths["impact"] = p
    except Exception:
        log.exception("impact render failed")
    try:
        p = chart_dir / "cumulative.png"
        render_cumulative(years=years, total_payments=total_payments,
                          term_years=term_years, out_path=p, currency=ccy)
        urls["cumulative"] = f"/api/charts/{rid}/cumulative.png"
        paths["cumulative"] = p
    except Exception:
        log.exception("cumulative render failed")
    try:
        p = chart_dir / "maturity.png"
        render_maturity(bands=res_dict["maturity_bands"], out_path=p, currency=ccy)
        urls["maturity"] = f"/api/charts/{rid}/maturity.png"
        paths["maturity"] = p
    except Exception:
        log.exception("maturity render failed")
    return urls, paths


def analyse(
    lease_dict_or_obj,
    *,
    skip_ai: bool = False,
    render_charts: bool = True,
    run_id: str | None = None,
) -> AnalysisResult:
    started = time.time()
    rid = run_id or _build_run_id()

    if isinstance(lease_dict_or_obj, LeaseInput):
        lease = lease_dict_or_obj
    elif isinstance(lease_dict_or_obj, dict):
        lease = parse_lease(lease_dict_or_obj)
    else:
        raise TypeError(
            f"analyse expects LeaseInput or dict, got {type(lease_dict_or_obj).__name__}"
        )

    result = compute(lease)
    explainer = explain(result, skip_ai=skip_ai)

    res = AnalysisResult(
        run_id=rid,
        elapsed_ms=int((time.time() - started) * 1000),
        lease=lease,
        result=result,
        explainer=explainer,
    )

    if render_charts:
        urls, paths = _render_charts(rid, res.to_dict())
        res.charts = urls
        res.chart_paths = paths

    res.elapsed_ms = int((time.time() - started) * 1000)
    return res
