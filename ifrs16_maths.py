"""Day 16. IFRS 16 maths.

Computes everything a lessee needs from an IFRS 16 contract:

  - Lease liability at commencement = PV of future lease payments at IBR
  - ROU asset at commencement = liability + IDC + prepayments - incentives
  - Period-by-period amortisation: interest + principal + closing liability
  - Period-by-period depreciation: straight-line over shorter of term + useful life
  - Period P&L impact: interest + depreciation
  - Period BS impact: ROU asset (net), lease liability (gross)
  - Current vs non-current split: next 12 months of principal due
  - Cash-flow split: principal (financing), interest (operating)
  - Maturity analysis (IFRS 16 para 58): undiscounted payments by year band

All maths is pure. The orchestrator pipeline combines this with the
parsed input + charts + writers.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from dateutil.relativedelta import relativedelta
from lease_schema import LeaseInput

# ---------------------------------------------------------------------
# Row dataclasses (one per period)
# ---------------------------------------------------------------------

@dataclass
class SchedulePeriod:
    period: int                 # 1-indexed
    period_end_date: date       # last day of the period (or payment date for BOP)
    opening_liability: float
    payment: float
    interest: float
    principal: float
    closing_liability: float
    depreciation: float
    pl_impact: float            # interest + depreciation
    rou_net: float              # ROU asset after cumulative depreciation
    cumulative_interest: float
    cumulative_principal: float
    cumulative_depreciation: float

    def to_dict(self) -> dict:
        return {
            "period": self.period,
            "period_end_date": self.period_end_date.isoformat(),
            "opening_liability": self.opening_liability,
            "payment": self.payment,
            "interest": self.interest,
            "principal": self.principal,
            "closing_liability": self.closing_liability,
            "depreciation": self.depreciation,
            "pl_impact": self.pl_impact,
            "rou_net": self.rou_net,
            "cumulative_interest": self.cumulative_interest,
            "cumulative_principal": self.cumulative_principal,
            "cumulative_depreciation": self.cumulative_depreciation,
        }


@dataclass
class YearImpact:
    fiscal_year: int                   # year ending containing period_end_date
    period_start_date: date            # earliest period_end in the year
    period_end_date: date              # latest period_end in the year
    payments: float
    interest: float
    principal: float
    depreciation: float
    pl_impact: float
    closing_liability: float
    rou_net_year_end: float
    current_liability: float           # principal due in next 12 months from year-end
    non_current_liability: float       # remainder

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__
                if k not in ("period_start_date", "period_end_date")} | {
            "period_start_date": self.period_start_date.isoformat(),
            "period_end_date": self.period_end_date.isoformat(),
        }


@dataclass
class MaturityBand:
    label: str       # 'within_1y', '1_to_2y', ...
    years: tuple[int, int] | tuple[int, None]    # inclusive, None means ">N"
    amount: float    # undiscounted

    def to_dict(self) -> dict:
        return {"label": self.label, "min_year": self.years[0],
                "max_year": self.years[1], "amount": self.amount}


@dataclass
class IFRS16Result:
    lease: LeaseInput
    liability_at_commencement: float
    rou_asset_at_commencement: float
    total_payments: float
    total_interest: float
    total_depreciation: float
    total_pl_impact: float
    schedule: list[SchedulePeriod] = field(default_factory=list)
    years: list[YearImpact] = field(default_factory=list)
    maturity_bands: list[MaturityBand] = field(default_factory=list)

    @property
    def headline(self) -> dict:
        first_year = self.years[0] if self.years else None
        return {
            "lease_id": self.lease.lease_id,
            "name": self.lease.name,
            "currency": self.lease.currency,
            "term_months": self.lease.lease_term_months,
            "payment": self.lease.payment_amount,
            "payment_frequency": self.lease.payment_frequency,
            "incremental_borrowing_rate": self.lease.incremental_borrowing_rate,
            "liability_at_commencement": self.liability_at_commencement,
            "rou_asset_at_commencement": self.rou_asset_at_commencement,
            "total_payments": self.total_payments,
            "total_interest": self.total_interest,
            "total_depreciation": self.total_depreciation,
            "total_pl_impact": self.total_pl_impact,
            "year_1_interest": (first_year.interest if first_year else 0.0),
            "year_1_depreciation": (first_year.depreciation if first_year else 0.0),
            "year_1_pl_impact": (first_year.pl_impact if first_year else 0.0),
        }

    def to_dict(self) -> dict:
        return {
            "lease": self.lease.to_dict(),
            "headline": self.headline,
            "schedule": [p.to_dict() for p in self.schedule],
            "years": [y.to_dict() for y in self.years],
            "maturity_bands": [b.to_dict() for b in self.maturity_bands],
            "liability_at_commencement": self.liability_at_commencement,
            "rou_asset_at_commencement": self.rou_asset_at_commencement,
            "total_payments": self.total_payments,
            "total_interest": self.total_interest,
            "total_depreciation": self.total_depreciation,
            "total_pl_impact": self.total_pl_impact,
        }


# ---------------------------------------------------------------------
# Core maths
# ---------------------------------------------------------------------

def present_value(
    payment: float, periodic_rate: float, n_periods: int,
    *, timing: str = "end",
) -> float:
    """Present value of an annuity. timing='end' = ordinary, 'start' = annuity due."""
    if n_periods <= 0:
        return 0.0
    if periodic_rate == 0:
        return payment * n_periods
    pv_ordinary = payment * (1 - (1 + periodic_rate) ** -n_periods) / periodic_rate
    if timing == "start":
        return pv_ordinary * (1 + periodic_rate)
    return pv_ordinary


def _period_end_date(commencement: date, period: int, months_per_period: int) -> date:
    """The last day of the n-th payment period (1-indexed)."""
    end = commencement + relativedelta(months=period * months_per_period) - relativedelta(days=1)
    return end


def amortisation_schedule(lease: LeaseInput) -> list[SchedulePeriod]:
    """Build the period-by-period schedule.

    Convention:
      - 'end' timing: opening liability accrues interest over the period;
        payment at period end reduces it.
      - 'start' timing: payment at the START of period reduces opening
        liability first; interest then accrues on (opening - payment).
        At period 1, the "opening liability" is the PV of payments at
        commencement-date which already discounts the first payment to t=0
        for ordinary annuity OR keeps it at face value for annuity due.
    """
    periodic_rate = lease.periodic_rate
    n_periods = lease.total_periods
    payment = lease.payment_amount
    timing = lease.payment_timing
    months_per_period = lease.months_per_period

    liability = present_value(payment, periodic_rate, n_periods, timing=timing)

    # Depreciation: straight-line over depreciation_months, but reported per period.
    # ROU at t=0 = liability + IDC + prepayments - incentives
    rou_0 = (
        liability
        + lease.initial_direct_costs
        + lease.prepayments
        - lease.lease_incentives_received
    )
    n_dep_periods = lease.depreciation_months // months_per_period
    dep_per_period = (rou_0 / n_dep_periods) if n_dep_periods > 0 else 0.0

    schedule: list[SchedulePeriod] = []
    cum_interest = 0.0
    cum_principal = 0.0
    cum_depreciation = 0.0
    opening = liability

    for p in range(1, n_periods + 1):
        if timing == "start":
            # Payment first (at start of period), then interest on remainder
            principal_proxy = payment   # for first slice, we still need to derive interest
            after_payment = opening - payment
            interest = after_payment * periodic_rate
            closing = after_payment + interest
            principal = payment - interest
            # numerical safety on principal sign in the last period
        else:   # 'end'
            interest = opening * periodic_rate
            principal = payment - interest
            closing = opening - principal

        # Numerical reconciliation on the final period -- close any drift to 0
        if p == n_periods:
            principal = opening if timing == "end" else (opening - 0.0)
            closing = max(0.0, opening - principal) if timing == "end" else 0.0
            if timing == "end":
                interest = payment - principal
            # else: keep interest as derived; close = 0

        # Depreciation: only for as many periods as we depreciate
        dep = dep_per_period if p <= n_dep_periods else 0.0

        cum_interest += interest
        cum_principal += principal
        cum_depreciation += dep

        rou_net = max(0.0, rou_0 - cum_depreciation)

        schedule.append(SchedulePeriod(
            period=p,
            period_end_date=_period_end_date(
                lease.commencement_date, p, months_per_period,
            ),
            opening_liability=opening,
            payment=payment,
            interest=interest,
            principal=principal,
            closing_liability=max(0.0, closing) if p == n_periods else closing,
            depreciation=dep,
            pl_impact=interest + dep,
            rou_net=rou_net,
            cumulative_interest=cum_interest,
            cumulative_principal=cum_principal,
            cumulative_depreciation=cum_depreciation,
        ))
        opening = closing
        if abs(opening) < 1e-6:
            opening = 0.0

    return schedule


def aggregate_by_fiscal_year(
    schedule: list[SchedulePeriod], lease: LeaseInput,
) -> list[YearImpact]:
    """Group periods by calendar year ending containing each period_end_date,
    then compute year-end balance figures + current/non-current split."""
    if not schedule:
        return []

    by_year: dict[int, list[SchedulePeriod]] = {}
    for p in schedule:
        by_year.setdefault(p.period_end_date.year, []).append(p)

    out: list[YearImpact] = []
    for y in sorted(by_year):
        rows = by_year[y]
        last = rows[-1]
        first = rows[0]

        # Current liability = principal due in next 12 months from period_end of last
        ref_end = last.period_end_date
        cutoff = ref_end + relativedelta(months=12)
        current = sum(
            p.principal
            for p in schedule
            if p.period > last.period and p.period_end_date <= cutoff
        )
        # Non-current = remainder (everything beyond the next 12 months)
        non_current = sum(
            p.principal
            for p in schedule
            if p.period > last.period and p.period_end_date > cutoff
        )

        out.append(YearImpact(
            fiscal_year=y,
            period_start_date=first.period_end_date,
            period_end_date=last.period_end_date,
            payments=sum(p.payment for p in rows),
            interest=sum(p.interest for p in rows),
            principal=sum(p.principal for p in rows),
            depreciation=sum(p.depreciation for p in rows),
            pl_impact=sum(p.pl_impact for p in rows),
            closing_liability=last.closing_liability,
            rou_net_year_end=last.rou_net,
            current_liability=current,
            non_current_liability=non_current,
        ))
    return out


# Year bands per IFRS 16 para 58 (maturity analysis of undiscounted payments)
_BANDS = (
    ("within_1y", (0, 1)),
    ("1_to_2y",   (1, 2)),
    ("2_to_3y",   (2, 3)),
    ("3_to_4y",   (3, 4)),
    ("4_to_5y",   (4, 5)),
    ("after_5y",  (5, None)),
)


def maturity_analysis(
    schedule: list[SchedulePeriod], commencement: date,
) -> list[MaturityBand]:
    """Undiscounted lease payments grouped into IFRS 16 maturity bands,
    measured from the commencement date (or, in practice, the reporting
    date; for the calculator's first run we use commencement)."""
    out: list[MaturityBand] = []
    for label, (lo, hi) in _BANDS:
        lo_cut = commencement + relativedelta(years=lo)
        hi_cut = (commencement + relativedelta(years=hi)) if hi is not None else None
        total = 0.0
        for p in schedule:
            # Use period_end_date as the payment-due date
            d = p.period_end_date
            if d > lo_cut and (hi_cut is None or d <= hi_cut):
                total += p.payment
        out.append(MaturityBand(
            label=label,
            years=(lo, hi),
            amount=total,
        ))
    return out


# ---------------------------------------------------------------------
# Public entry
# ---------------------------------------------------------------------

def compute(lease: LeaseInput) -> IFRS16Result:
    periodic_rate = lease.periodic_rate
    n_periods = lease.total_periods
    payment = lease.payment_amount

    liability_at_commencement = present_value(
        payment, periodic_rate, n_periods, timing=lease.payment_timing,
    )
    rou_at_commencement = (
        liability_at_commencement
        + lease.initial_direct_costs
        + lease.prepayments
        - lease.lease_incentives_received
    )

    schedule = amortisation_schedule(lease)
    years = aggregate_by_fiscal_year(schedule, lease)
    bands = maturity_analysis(schedule, lease.commencement_date)

    total_payments = sum(p.payment for p in schedule)
    total_interest = sum(p.interest for p in schedule)
    total_depreciation = sum(p.depreciation for p in schedule)
    total_pl_impact = total_interest + total_depreciation

    return IFRS16Result(
        lease=lease,
        liability_at_commencement=liability_at_commencement,
        rou_asset_at_commencement=rou_at_commencement,
        total_payments=total_payments,
        total_interest=total_interest,
        total_depreciation=total_depreciation,
        total_pl_impact=total_pl_impact,
        schedule=schedule,
        years=years,
        maturity_bands=bands,
    )
