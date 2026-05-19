"""Day 16. AI explainer for the IFRS 16 schedule.

DeepSeek V4 gets the headline figures, 2-3 sample periods from the
amortisation schedule, the year-by-year totals, and the maturity
analysis. Returns plain-English explanations a non-accountant can
follow, plus an IFRS-16-aware 'how to disclose' checklist.

Cost target ~$0.0005 per call. JSON mode, max 1500 tokens.

The fallback writer uses canned IFRS-16 explanations and the actual
numerics so the UI works offline.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from ifrs16_maths import IFRS16Result

from shared.deepseek_client import CallResult, ask_deepseek_json_with_stats

log = logging.getLogger(__name__)

_SYSTEM = (
    "You are a financial-reporting editor who explains IFRS 16 lease "
    "accounting in plain English to a non-accountant CFO. Your job is "
    "to take a pre-computed lease amortisation schedule + headline "
    "figures and produce explanations of each line of the output.\n\n"

    "Return a single JSON object:\n"
    "{\n"
    "  \"headline\": str, ONE sentence citing a specific currency "
    "figure (under 25 words).\n"
    "  \"line_explanations\": list of objects, one per concept. Each: "
    "{\"line\": str (e.g. 'Lease liability at commencement'), "
    "\"plain_english\": str (under 40 words; how to read the figure)}.\n"
    "  \"front_loading_note\": str, 2 to 3 sentences explaining WHY "
    "IFRS 16 produces a front-loaded P&L vs old IAS 17 straight-line.\n"
    "  \"watch_for\": list of 3 to 4 short strings, each a real-world "
    "risk (renewal options, indexation, restoration, modification, "
    "short-life / low-value exemptions).\n"
    "  \"disclosure_checklist\": list of 3 to 5 short strings, each a "
    "specific IFRS 16 disclosure the entity must include (cite real "
    "paragraph references where possible).\n"
    "}\n\n"

    "Rules:\n"
    "- Cite figures with currency code, no fabrication.\n"
    "- Stay specific to the lease being analysed.\n"
    "- Reference real IFRS 16 paragraphs (51, 53, 58, 59) only when "
    "you mean them.\n"
    "- Do NOT give entity-specific tax advice; flag deferred-tax as a "
    "consideration only."
)


_LINE_NAMES = (
    "Lease liability at commencement",
    "Right-of-use (ROU) asset at commencement",
    "Interest expense (yearly)",
    "Depreciation (yearly)",
    "P&L impact (yearly)",
    "Closing lease liability",
    "Current vs non-current split",
    "Maturity analysis (IFRS 16.58)",
)


@dataclass
class LineExplanation:
    line: str
    plain_english: str
    source: str = "deepseek"

    def to_dict(self) -> dict:
        return {"line": self.line, "plain_english": self.plain_english,
                "source": self.source}


@dataclass
class ExplainerResult:
    headline: str
    line_explanations: list[LineExplanation]
    front_loading_note: str
    watch_for: list[str]
    disclosure_checklist: list[str]
    call: CallResult | None = None
    source: str = "deepseek"

    def to_dict(self) -> dict:
        return {
            "headline": self.headline,
            "line_explanations": [e.to_dict() for e in self.line_explanations],
            "front_loading_note": self.front_loading_note,
            "watch_for": list(self.watch_for),
            "disclosure_checklist": list(self.disclosure_checklist),
            "source": self.source,
            "cost_usd": (self.call.cost_usd if self.call else 0.0),
            "model": (self.call.model if self.call else "deterministic"),
            "latency_ms": (self.call.latency_ms if self.call else 0),
            "input_tokens": (self.call.input_tokens if self.call else 0),
            "output_tokens": (self.call.output_tokens if self.call else 0),
        }


# ----------------------------------------------------------------------
# Fallback (deterministic, IFRS 16-accurate canned phrasing)
# ----------------------------------------------------------------------

def _fmt_money(ccy: str, v: float | None) -> str:
    if v is None:
        return "n/a"
    return f"{ccy} {v:,.0f}"


def fallback_explain(result: IFRS16Result) -> ExplainerResult:
    lease = result.lease
    ccy = lease.currency
    h = result.headline

    headline = (
        f"This {lease.lease_term_months // 12}-year lease brings "
        f"{_fmt_money(ccy, h['liability_at_commencement'])} of liability "
        f"and {_fmt_money(ccy, h['rou_asset_at_commencement'])} of "
        f"right-of-use asset onto the balance sheet at day one."
    )

    line_explanations = [
        LineExplanation(
            line="Lease liability at commencement",
            plain_english=(
                f"The present value ({_fmt_money(ccy, h['liability_at_commencement'])}) "
                f"of all remaining lease payments, discounted at the incremental "
                f"borrowing rate ({h['incremental_borrowing_rate'] * 100:.2f}%). "
                f"Per IFRS 16 para 26."
            ),
            source="fallback",
        ),
        LineExplanation(
            line="Right-of-use (ROU) asset at commencement",
            plain_english=(
                f"The lease liability ({_fmt_money(ccy, h['liability_at_commencement'])}) "
                f"plus initial direct costs and prepayments, less any lease "
                f"incentives received. Settles at "
                f"{_fmt_money(ccy, h['rou_asset_at_commencement'])}. Per IFRS 16 para 24."
            ),
            source="fallback",
        ),
        LineExplanation(
            line="Interest expense (yearly)",
            plain_english=(
                f"The unwinding of the lease liability discount. Year 1 alone is "
                f"{_fmt_money(ccy, h['year_1_interest'])}. Higher in early years "
                f"because interest is calculated on a falling liability balance."
            ),
            source="fallback",
        ),
        LineExplanation(
            line="Depreciation (yearly)",
            plain_english=(
                f"Straight-line write-down of the ROU asset over the lease term "
                f"(or useful life, if shorter). Year 1 depreciation is "
                f"{_fmt_money(ccy, h['year_1_depreciation'])}. Per IFRS 16 para 31."
            ),
            source="fallback",
        ),
        LineExplanation(
            line="P&L impact (yearly)",
            plain_english=(
                f"Total cost in the income statement each year: interest plus "
                f"depreciation. Year 1: {_fmt_money(ccy, h['year_1_pl_impact'])}. "
                f"Over the full term: {_fmt_money(ccy, h['total_pl_impact'])} "
                f"(equals total cash paid)."
            ),
            source="fallback",
        ),
        LineExplanation(
            line="Closing lease liability",
            plain_english=(
                "Opening balance plus interest accrued, less the cash payment. "
                "Falls to zero on the final period as the principal is fully paid."
            ),
            source="fallback",
        ),
        LineExplanation(
            line="Current vs non-current split",
            plain_english=(
                "At each balance-sheet date, the principal portion due in the next "
                "12 months is current; the rest is non-current. Per IAS 1 para 60."
            ),
            source="fallback",
        ),
        LineExplanation(
            line="Maturity analysis (IFRS 16.58)",
            plain_english=(
                f"Undiscounted lease payments grouped into 1y / 1-2y / 2-3y / 3-4y "
                f"/ 4-5y / >5y bands. Total over the full term: "
                f"{_fmt_money(ccy, h['total_payments'])}."
            ),
            source="fallback",
        ),
    ]

    front_loading_note = (
        "IFRS 16 splits the old single 'rental expense' into TWO charges: "
        "interest on the lease liability (front-loaded as the balance falls) "
        "plus straight-line depreciation of the ROU asset (flat). "
        "Even though TOTAL cost over the lease term equals total cash paid, "
        "the SHAPE is heavier in early years vs the flat IAS 17 line. "
        "EBITDA improves vs IAS 17 (depreciation is below the line); "
        "interest cover ratios tighten."
    )

    watch_for = [
        "Renewal / break options: only include in the term if reasonably certain to exercise (IFRS 16.18).",
        "Indexation clauses: variable lease payments linked to CPI are remeasured when the rate changes (IFRS 16.42).",
        "Lease modifications: term extensions, scope changes, or rate cuts require remeasurement of liability + ROU.",
        "Restoration / dilapidations: any expected end-of-lease costs add to the ROU at commencement (IAS 37 + IFRS 16.24c).",
    ]

    disclosure_checklist = [
        "Carrying amount of ROU assets by class and total at year-end (IFRS 16.53).",
        "Interest expense on lease liabilities (IFRS 16.53(b)).",
        "Depreciation charge on ROU by class (IFRS 16.53(a)).",
        "Total cash outflow for leases in the period (IFRS 16.53(g)).",
        "Maturity analysis of lease liabilities, undiscounted (IFRS 16.58).",
    ]

    return ExplainerResult(
        headline=headline,
        line_explanations=line_explanations,
        front_loading_note=front_loading_note,
        watch_for=watch_for,
        disclosure_checklist=disclosure_checklist,
        source="fallback",
    )


# ----------------------------------------------------------------------
# Live caller
# ----------------------------------------------------------------------

def _build_prompt(result: IFRS16Result) -> str:
    lease = result.lease
    ccy = lease.currency
    h = result.headline
    sched_sample = result.schedule[:3] + result.schedule[-2:] if len(result.schedule) > 5 else result.schedule
    years = result.years
    bands = result.maturity_bands

    lines: list[str] = []
    lines.append(f"Lease name: {lease.name}")
    lines.append(f"Currency: {ccy}")
    lines.append(f"Term: {lease.lease_term_months} months, "
                 f"{lease.payment_frequency}, payment "
                 f"{ccy} {lease.payment_amount:,.2f} at "
                 f"{lease.payment_timing} of period")
    lines.append(f"IBR: {lease.incremental_borrowing_rate * 100:.2f}% pa")
    if lease.initial_direct_costs or lease.prepayments or lease.lease_incentives_received:
        lines.append(
            f"Day-one adjustments: IDC {ccy} {lease.initial_direct_costs:,.0f}, "
            f"prepayments {ccy} {lease.prepayments:,.0f}, "
            f"incentives {ccy} {lease.lease_incentives_received:,.0f}"
        )
    lines.append("")
    lines.append("Headline figures:")
    lines.append(f"  Liability at commencement: {ccy} {h['liability_at_commencement']:,.2f}")
    lines.append(f"  ROU asset at commencement: {ccy} {h['rou_asset_at_commencement']:,.2f}")
    lines.append(f"  Total payments over term: {ccy} {h['total_payments']:,.2f}")
    lines.append(f"  Total interest: {ccy} {h['total_interest']:,.2f}")
    lines.append(f"  Total depreciation: {ccy} {h['total_depreciation']:,.2f}")
    lines.append(f"  Total P&L impact: {ccy} {h['total_pl_impact']:,.2f}")
    lines.append(f"  Year-1 interest: {ccy} {h['year_1_interest']:,.2f}")
    lines.append(f"  Year-1 depreciation: {ccy} {h['year_1_depreciation']:,.2f}")
    lines.append(f"  Year-1 P&L impact: {ccy} {h['year_1_pl_impact']:,.2f}")
    lines.append("")
    lines.append("Sample schedule periods (period | opening_liab | interest | principal | closing_liab):")
    for p in sched_sample:
        lines.append(
            f"  {p.period:>4} | {p.opening_liability:>12,.2f} | {p.interest:>10,.2f} | "
            f"{p.principal:>10,.2f} | {p.closing_liability:>12,.2f}"
        )
    lines.append("")
    lines.append("Year-by-year summary (year | interest | depreciation | P&L | closing_liab | current_liab):")
    for y in years:
        lines.append(
            f"  {y.fiscal_year} | {y.interest:>10,.2f} | {y.depreciation:>10,.2f} | "
            f"{y.pl_impact:>10,.2f} | {y.closing_liability:>12,.2f} | {y.current_liability:>10,.2f}"
        )
    lines.append("")
    lines.append("Maturity analysis (undiscounted) per IFRS 16.58:")
    for b in bands:
        lines.append(f"  {b.label}: {ccy} {b.amount:,.2f}")
    lines.append("")
    lines.append("Produce the JSON as specified.")
    return "\n".join(lines)


def fetch_explanations(
    result: IFRS16Result, *, max_tokens: int = 1500,
) -> ExplainerResult:
    prompt = _build_prompt(result)
    parsed, call = ask_deepseek_json_with_stats(
        prompt, system=_SYSTEM, max_tokens=max_tokens,
    )

    raw_lines = parsed.get("line_explanations") or []
    lines: list[LineExplanation] = []
    for r in raw_lines:
        lines.append(LineExplanation(
            line=str(r.get("line", "")).strip(),
            plain_english=str(r.get("plain_english", "")).strip(),
        ))

    return ExplainerResult(
        headline=str(parsed.get("headline", "")).strip() or "(no headline)",
        line_explanations=lines,
        front_loading_note=str(parsed.get("front_loading_note", "")).strip(),
        watch_for=[
            str(x).strip() for x in (parsed.get("watch_for") or [])
            if str(x).strip()
        ][:5],
        disclosure_checklist=[
            str(x).strip() for x in (parsed.get("disclosure_checklist") or [])
            if str(x).strip()
        ][:6],
        call=call,
    )


def explain(result: IFRS16Result, *, skip_ai: bool = False) -> ExplainerResult:
    if skip_ai:
        return fallback_explain(result)
    try:
        return fetch_explanations(result)
    except Exception:
        log.exception("AI explainer failed; using deterministic fallback")
        return fallback_explain(result)
