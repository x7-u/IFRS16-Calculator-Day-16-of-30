"""Day 16. Lease schema tests."""
from __future__ import annotations

from datetime import date

import pytest
from lease_schema import LeaseInputError, parse_lease


def _good() -> dict:
    return {
        "commencement_date": "2026-04-01",
        "lease_term_months": 60,
        "payment_amount": 10_000,
        "payment_frequency": "annual",
        "payment_timing": "end",
        "incremental_borrowing_rate": 0.05,
    }


def test_parse_happy_path():
    lease = parse_lease(_good())
    assert lease.lease_term_months == 60
    assert lease.payment_frequency == "annual"
    assert lease.commencement_date == date(2026, 4, 1)


def test_parse_rejects_zero_payment():
    bad = _good()
    bad["payment_amount"] = 0
    with pytest.raises(LeaseInputError, match="payment_amount"):
        parse_lease(bad)


def test_parse_rejects_negative_term():
    bad = _good()
    bad["lease_term_months"] = -1
    with pytest.raises(LeaseInputError, match="lease_term_months"):
        parse_lease(bad)


def test_parse_rejects_unknown_frequency():
    bad = _good()
    bad["payment_frequency"] = "weekly"
    with pytest.raises(LeaseInputError, match="payment_frequency"):
        parse_lease(bad)


def test_parse_rejects_unknown_currency():
    bad = _good()
    bad["currency"] = "ZZZ"
    with pytest.raises(LeaseInputError, match="currency"):
        parse_lease(bad)


def test_parse_rejects_excessive_ibr():
    bad = _good()
    bad["incremental_borrowing_rate"] = 1.5
    with pytest.raises(LeaseInputError, match="incremental_borrowing_rate"):
        parse_lease(bad)


def test_parse_rejects_negative_idc():
    bad = _good()
    bad["initial_direct_costs"] = -100
    with pytest.raises(LeaseInputError, match="initial_direct_costs"):
        parse_lease(bad)


def test_term_must_be_divisible_by_frequency():
    bad = _good()
    bad["payment_frequency"] = "quarterly"
    bad["lease_term_months"] = 7   # not divisible by 3
    with pytest.raises(LeaseInputError, match="multiple of"):
        parse_lease(bad)


def test_defaults_applied():
    lease = parse_lease(_good())
    assert lease.currency == "GBP"
    assert lease.initial_direct_costs == 0
    assert lease.prepayments == 0
    assert lease.lease_incentives_received == 0


def test_to_dict_round_trip():
    lease = parse_lease(_good())
    d = lease.to_dict()
    for k in ("commencement_date", "lease_term_months", "payment_amount",
              "payment_frequency", "payment_timing",
              "incremental_borrowing_rate", "_derived"):
        assert k in d
    derived = d["_derived"]
    assert derived["total_periods"] == 5
    assert derived["payments_per_year"] == 1


def test_periodic_rate_compounds_annual():
    lease = parse_lease({**_good(), "payment_frequency": "monthly",
                         "lease_term_months": 12})
    # Monthly periodic rate compounded should equal annual 0.05
    r_m = lease.periodic_rate
    assert abs((1 + r_m) ** 12 - 1.05) < 1e-9


def test_zero_ibr_allowed():
    lease = parse_lease({**_good(), "incremental_borrowing_rate": 0})
    assert lease.incremental_borrowing_rate == 0
    assert lease.periodic_rate == 0
