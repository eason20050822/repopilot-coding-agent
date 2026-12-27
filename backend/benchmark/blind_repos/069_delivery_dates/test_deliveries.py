from datetime import date

import pytest

from calendar_months import shift_month
from subscriptions import delivery_dates, upcoming


def test_january_thirtieth_survives_february():
    assert delivery_dates(date(2025, 1, 30), 3) == [
        date(2025, 1, 30), date(2025, 2, 28), date(2025, 3, 30)
    ]


def test_fall_schedule_returns_to_day_thirty_one():
    start = date(2025, 8, 31)
    assert upcoming(start, 3, date(2025, 9, 30)) == [date(2025, 9, 30), date(2025, 10, 31)]


def test_actual_february_start_keeps_its_day():
    assert delivery_dates(date(2025, 2, 28), 3) == [
        date(2025, 2, 28), date(2025, 3, 28), date(2025, 4, 28)
    ]


def test_leap_february_has_a_twenty_ninth():
    assert shift_month(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert shift_month(date(2024, 3, 31), -1) == date(2024, 2, 29)


def test_quarterly_across_new_year():
    assert delivery_dates(date(2025, 11, 15), 2, every=3) == [
        date(2025, 11, 15), date(2026, 2, 15)
    ]


def test_empty_and_invalid_plans():
    assert delivery_dates(date(2026, 1, 1), 0) == []
    with pytest.raises(ValueError):
        delivery_dates(date(2026, 1, 1), 3, every=0)
    with pytest.raises(ValueError):
        delivery_dates(date(2026, 1, 1), -1)
