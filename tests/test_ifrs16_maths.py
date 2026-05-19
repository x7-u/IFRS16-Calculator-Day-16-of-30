"""Day 16. IFRS 16 maths tests, validated against textbook values."""
from __future__ import annotations

from datetime import date

import pytest
from ifrs16_maths import compute, present_value
from lease_schema import LeaseInput


def _textbook_lease() -> LeaseInput:
    """5-year, GBP 10,000/year in arrears, 5% IBR. PV = GBP 43,294.77."""
    return LeaseInput(
        lease_id="T1", name="Textbook",
        commencement_date=date(2026, 1, 1),
        lease_term_months=60,
        payment_amount=10_000.0,
        payment_frequency="annual",
        payment_timing="end",
        incremental_borrowing_rate=0.05,
    )


def test_pv_matches_textbook_ordinary_annuity():
    pv = present_value(10_000.0, 0.05, 5, timing="end")
    assert abs(pv - 43_294.77) < 0.01


def test_pv_annuity_due_factor():
    pv_ord = present_value(10_000.0, 0.05, 5, timing="end")
    pv_due = present_value(10_000.0, 0.05, 5, timing="start")
    assert abs(pv_due - pv_ord * 1.05) < 0.01


def test_compute_textbook_liability():
    res = compute(_textbook_lease())
    assert abs(res.liability_at_commencement - 43_294.77) < 0.01


def test_total_interest_equals_payments_minus_principal():
    res = compute(_textbook_lease())
    total_payments = res.total_payments
    total_principal = sum(p.principal for p in res.schedule)
    total_interest = sum(p.interest for p in res.schedule)
    assert abs(total_principal - res.liability_at_commencement) < 0.05
    assert abs(total_interest - (total_payments - total_principal)) < 0.05


def test_total_depreciation_equals_rou():
    res = compute(_textbook_lease())
    total_dep = sum(p.depreciation for p in res.schedule)
    assert abs(total_dep - res.rou_asset_at_commencement) < 0.01


def test_interest_plus_principal_equals_payment_per_period():
    res = compute(_textbook_lease())
    for p in res.schedule:
        assert abs((p.interest + p.principal) - p.payment) < 0.01, p


def test_front_loaded_pl_year1_higher_than_year_n():
    res = compute(_textbook_lease())
    y1 = res.years[0].pl_impact
    yN = res.years[-1].pl_impact
    assert y1 > yN, "IFRS 16 P&L should be front-loaded"


def test_total_pl_equals_total_payments_when_no_idc_or_incentives():
    res = compute(_textbook_lease())
    assert abs(res.total_pl_impact - res.total_payments) < 0.05


def test_idc_adjusts_rou_not_liability():
    base = _textbook_lease()
    base.initial_direct_costs = 2_000.0
    res = compute(base)
    assert abs(res.liability_at_commencement - 43_294.77) < 0.01
    assert abs(res.rou_asset_at_commencement - 45_294.77) < 0.01


def test_incentives_reduce_rou():
    base = _textbook_lease()
    base.lease_incentives_received = 1_500.0
    res = compute(base)
    assert abs(res.liability_at_commencement - 43_294.77) < 0.01
    assert abs(res.rou_asset_at_commencement - (43_294.77 - 1_500.0)) < 0.01


def test_quarterly_vs_annual_pv_at_same_annual_rate():
    """A monthly schedule at 5% effective annual should PV to a different
    number than the annual one because of compounding differences."""
    annual = LeaseInput(
        commencement_date=date(2026, 1, 1),
        lease_term_months=12, payment_amount=12_000,
        payment_frequency="annual", payment_timing="end",
        incremental_borrowing_rate=0.05,
    )
    monthly = LeaseInput(
        commencement_date=date(2026, 1, 1),
        lease_term_months=12, payment_amount=1_000,
        payment_frequency="monthly", payment_timing="end",
        incremental_borrowing_rate=0.05,
    )
    # Both lease totals are GBP 12,000 over the year.
    a = compute(annual).liability_at_commencement
    m = compute(monthly).liability_at_commencement
    # Monthly PV is HIGHER (payments come earlier) so liability is closer to face.
    assert m > a


def test_ibr_zero_pv_equals_sum_of_payments():
    lease = LeaseInput(
        commencement_date=date(2026, 1, 1),
        lease_term_months=36, payment_amount=500,
        payment_frequency="monthly", payment_timing="end",
        incremental_borrowing_rate=0.0,
    )
    res = compute(lease)
    assert abs(res.liability_at_commencement - 36 * 500) < 0.01


def test_one_period_lease_works():
    lease = LeaseInput(
        commencement_date=date(2026, 1, 1),
        lease_term_months=12, payment_amount=10_000,
        payment_frequency="annual", payment_timing="end",
        incremental_borrowing_rate=0.05,
    )
    res = compute(lease)
    assert len(res.schedule) == 1
    assert abs(res.schedule[0].closing_liability) < 0.01
    assert abs(res.liability_at_commencement - 10_000 / 1.05) < 0.01


def test_maturity_bands_sum_to_total_payments():
    res = compute(_textbook_lease())
    band_total = sum(b.amount for b in res.maturity_bands)
    assert abs(band_total - res.total_payments) < 0.05


def test_current_liability_is_next_12_months_principal():
    res = compute(_textbook_lease())
    # For an annual lease, the year-1 'current liability' (next 12m principal)
    # is exactly the principal of period 2 (the next payment after year-end)
    year_1 = res.years[0]
    # Year 1 ends 2026-12-31 (period 1 end); next period is 2027-12-31.
    period_2_principal = res.schedule[1].principal
    assert abs(year_1.current_liability - period_2_principal) < 0.05
