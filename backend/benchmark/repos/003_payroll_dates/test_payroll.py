from datetime import date

import pytest

from payroll import Contract, payable_days

MONDAY = date(2024, 2, 26)
THURSDAY = date(2024, 2, 29)
FRIDAY = date(2024, 3, 1)
SUNDAY = date(2024, 3, 3)
ALL_WEEK = Contract(MONDAY, SUNDAY)


def test_month_boundary():
    assert payable_days(ALL_WEEK, THURSDAY, FRIDAY, set()) == 2


def test_one_day_employee():
    shift = Contract(THURSDAY, THURSDAY)
    assert payable_days(shift, MONDAY, SUNDAY, set()) == 1


def test_contracted_end_precedes_period_end():
    contract = Contract(MONDAY, THURSDAY)
    assert payable_days(contract, MONDAY, SUNDAY, set()) == 4


def test_exclude_holidays_and_weekends():
    assert payable_days(ALL_WEEK, MONDAY, SUNDAY, {FRIDAY, SUNDAY}) == 4


def test_holiday_on_last_day():
    assert payable_days(ALL_WEEK, THURSDAY, FRIDAY, {FRIDAY}) == 1


def test_disjoint():
    assert payable_days(Contract(MONDAY, THURSDAY), FRIDAY, SUNDAY, set()) == 0


def test_range_validation():
    with pytest.raises(ValueError):
        payable_days(ALL_WEEK, FRIDAY, MONDAY, set())
