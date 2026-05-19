"""Day 16. Lease input schema for IFRS 16.

Captures the contract terms the calculator needs. All amounts in the
chosen currency; rates expressed as annual decimals (5% = 0.05).
Payment frequency is monthly / quarterly / annual. Payment timing is
'end' (ordinary annuity, payment at end of period) or 'start' (annuity
due, payment at start of period) -- materially affects PV.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


class LeaseInputError(ValueError):
    pass


PAYMENT_FREQUENCIES = ("monthly", "quarterly", "annual")
PAYMENT_TIMINGS = ("end", "start")
CURRENCIES = ("GBP", "USD", "EUR")


@dataclass
class LeaseInput:
    lease_id: str = "LEASE-0001"
    name: str = "Untitled lease"
    currency: str = "GBP"
    commencement_date: date = field(default_factory=lambda: date(2026, 1, 1))

    # Term + payments
    lease_term_months: int = 60
    payment_amount: float = 1_000.0
    payment_frequency: str = "monthly"     # monthly / quarterly / annual
    payment_timing: str = "end"            # end (ordinary annuity) / start (annuity due)
    incremental_borrowing_rate: float = 0.05   # annual, decimal

    # Day-one adjustments to ROU asset (per IFRS 16 para 24)
    initial_direct_costs: float = 0.0
    prepayments: float = 0.0
    lease_incentives_received: float = 0.0

    # Useful life of ROU asset; defaults to lease term if 0 or omitted
    asset_useful_life_months: int | None = None

    # Optional descriptive
    lessor: str = ""
    lessee: str = ""
    notes: str = ""

    @property
    def payments_per_year(self) -> int:
        return {"monthly": 12, "quarterly": 4, "annual": 1}[self.payment_frequency]

    @property
    def periodic_rate(self) -> float:
        """Effective rate per payment period (compounded annual)."""
        if self.incremental_borrowing_rate == 0:
            return 0.0
        return (1.0 + self.incremental_borrowing_rate) ** (1.0 / self.payments_per_year) - 1.0

    @property
    def total_periods(self) -> int:
        """Number of payment periods over the lease term."""
        months_per_period = 12 // self.payments_per_year
        # Round up to capture partial final period; reject non-divisible terms
        # in validation so this is always exact.
        return self.lease_term_months // months_per_period

    @property
    def months_per_period(self) -> int:
        return 12 // self.payments_per_year

    @property
    def depreciation_months(self) -> int:
        """Months over which the ROU asset depreciates (shorter of term and useful life)."""
        if self.asset_useful_life_months and self.asset_useful_life_months > 0:
            return min(self.asset_useful_life_months, self.lease_term_months)
        return self.lease_term_months

    def to_dict(self) -> dict:
        return {
            "lease_id": self.lease_id,
            "name": self.name,
            "currency": self.currency,
            "commencement_date": self.commencement_date.isoformat(),
            "lease_term_months": self.lease_term_months,
            "payment_amount": self.payment_amount,
            "payment_frequency": self.payment_frequency,
            "payment_timing": self.payment_timing,
            "incremental_borrowing_rate": self.incremental_borrowing_rate,
            "initial_direct_costs": self.initial_direct_costs,
            "prepayments": self.prepayments,
            "lease_incentives_received": self.lease_incentives_received,
            "asset_useful_life_months": self.asset_useful_life_months,
            "lessor": self.lessor,
            "lessee": self.lessee,
            "notes": self.notes,
            "_derived": {
                "payments_per_year": self.payments_per_year,
                "months_per_period": self.months_per_period,
                "periodic_rate": self.periodic_rate,
                "total_periods": self.total_periods,
                "depreciation_months": self.depreciation_months,
            },
        }


def _parse_date(s: str | date) -> date:
    if isinstance(s, date):
        return s
    s = (s or "").strip()
    if not s:
        raise LeaseInputError("commencement_date is required")
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise LeaseInputError(f"unrecognised date format: {s!r}")


def parse_lease(d: dict) -> LeaseInput:
    """Validate + normalise a loose dict into a LeaseInput.

    Required: commencement_date, lease_term_months, payment_amount,
    incremental_borrowing_rate.

    Defaults filled for everything else. Rejects:
      - payment_frequency / payment_timing / currency outside the enums
      - lease term not divisible by months_per_period
      - IBR outside [0, 0.50]
      - non-positive payment / term
      - negative initial direct costs / prepayments / incentives
    """
    if not isinstance(d, dict):
        raise LeaseInputError(f"expected dict, got {type(d).__name__}")

    def _get(key, default=None):
        return d.get(key, default)

    currency = str(_get("currency", "GBP")).upper().strip()
    if currency not in CURRENCIES:
        raise LeaseInputError(
            f"currency must be one of {CURRENCIES}; got {currency!r}"
        )

    frequency = str(_get("payment_frequency", "monthly")).lower().strip()
    if frequency not in PAYMENT_FREQUENCIES:
        raise LeaseInputError(
            f"payment_frequency must be one of {PAYMENT_FREQUENCIES}; got {frequency!r}"
        )

    timing = str(_get("payment_timing", "end")).lower().strip()
    if timing not in PAYMENT_TIMINGS:
        raise LeaseInputError(
            f"payment_timing must be one of {PAYMENT_TIMINGS}; got {timing!r}"
        )

    try:
        lease_term_months = int(_get("lease_term_months", 0) or 0)
    except (TypeError, ValueError) as e:
        raise LeaseInputError(f"lease_term_months not an integer: {e}") from e
    if lease_term_months <= 0:
        raise LeaseInputError("lease_term_months must be > 0")

    months_per_period = {"monthly": 1, "quarterly": 3, "annual": 12}[frequency]
    if lease_term_months % months_per_period != 0:
        raise LeaseInputError(
            f"lease_term_months ({lease_term_months}) must be a multiple of "
            f"{months_per_period} for {frequency} payments"
        )

    try:
        payment_amount = float(_get("payment_amount", 0) or 0)
    except (TypeError, ValueError) as e:
        raise LeaseInputError(f"payment_amount not a number: {e}") from e
    if payment_amount <= 0:
        raise LeaseInputError("payment_amount must be > 0")

    try:
        ibr = float(_get("incremental_borrowing_rate", 0.0))
    except (TypeError, ValueError) as e:
        raise LeaseInputError(f"incremental_borrowing_rate not a number: {e}") from e
    if not (0.0 <= ibr <= 0.50):
        raise LeaseInputError(
            f"incremental_borrowing_rate {ibr!r} outside reasonable range [0, 0.50]"
        )

    def _non_neg(key: str) -> float:
        v = float(_get(key, 0.0) or 0.0)
        if v < 0:
            raise LeaseInputError(f"{key} must be >= 0; got {v}")
        return v

    initial_direct_costs = _non_neg("initial_direct_costs")
    prepayments = _non_neg("prepayments")
    lease_incentives_received = _non_neg("lease_incentives_received")

    useful_life_raw = _get("asset_useful_life_months")
    asset_useful_life_months: int | None
    if useful_life_raw is None or str(useful_life_raw).strip() == "":
        asset_useful_life_months = None
    else:
        try:
            asset_useful_life_months = int(useful_life_raw)
        except (TypeError, ValueError) as e:
            raise LeaseInputError(
                f"asset_useful_life_months not an integer: {e}",
            ) from e
        if asset_useful_life_months <= 0:
            raise LeaseInputError("asset_useful_life_months must be > 0 when set")

    commencement = _parse_date(_get("commencement_date"))

    return LeaseInput(
        lease_id=str(_get("lease_id") or "LEASE-0001").strip()[:40],
        name=str(_get("name") or "Untitled lease").strip()[:120],
        currency=currency,
        commencement_date=commencement,
        lease_term_months=lease_term_months,
        payment_amount=payment_amount,
        payment_frequency=frequency,
        payment_timing=timing,
        incremental_borrowing_rate=ibr,
        initial_direct_costs=initial_direct_costs,
        prepayments=prepayments,
        lease_incentives_received=lease_incentives_received,
        asset_useful_life_months=asset_useful_life_months,
        lessor=str(_get("lessor") or "").strip()[:120],
        lessee=str(_get("lessee") or "").strip()[:120],
        notes=str(_get("notes") or "").strip(),
    )
