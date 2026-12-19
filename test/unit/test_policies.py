from datetime import datetime, timedelta, timezone
from decimal import Decimal

from library import policies

DUE = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


def test_due_date_adds_loan_period():
    assert policies.due_date(DUE, 21) == datetime(2026, 3, 22, 12, 0, tzinfo=timezone.utc)


def test_no_overdue_when_returned_on_time():
    assert policies.overdue_days(DUE, DUE) == 0
    assert policies.overdue_days(DUE, DUE - timedelta(days=3)) == 0


def test_started_day_counts_as_full_day():
    assert policies.overdue_days(DUE, DUE + timedelta(hours=1)) == 1
    assert policies.overdue_days(DUE, DUE + timedelta(days=1)) == 1
    assert policies.overdue_days(DUE, DUE + timedelta(days=1, minutes=1)) == 2


def test_late_fee_is_days_times_daily_rate():
    returned = DUE + timedelta(days=4, hours=2)
    assert policies.late_fee(DUE, returned, Decimal("5.00")) == Decimal("25.00")


def test_late_fee_is_capped():
    returned = DUE + timedelta(days=200)
    assert policies.late_fee(DUE, returned, Decimal("2.00")) == Decimal("120.00")


def test_late_fee_is_zero_when_on_time():
    assert policies.late_fee(DUE, DUE, Decimal("5.00")) == Decimal("0.00")


def test_damage_fee_is_percentage_of_price():
    assert policies.damage_fee(Decimal("400.00")) == Decimal("120.00")


def test_damage_fee_has_minimum():
    assert policies.damage_fee(Decimal("100.00")) == Decimal("50.00")


def test_damage_fee_without_price():
    assert policies.damage_fee(None) == policies.DEFAULT_DAMAGE_FEE


def test_renewal_extends_from_current_due_date():
    assert policies.renewed_due_date(DUE, 30) == DUE + timedelta(days=30)
