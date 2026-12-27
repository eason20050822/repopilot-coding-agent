from datetime import date

from subscriptions import delivery_dates, upcoming


def test_quarterly_schedule_recovers_after_leap_february():
    start = date(2023, 11, 30)
    assert upcoming(start, 4, date(2024, 2, 1), every=3) == [
        date(2024, 2, 29),
        date(2024, 5, 30),
        date(2024, 8, 30),
    ]


def test_original_leap_day_returns_in_four_years():
    dates = delivery_dates(date(2024, 2, 29), 5, every=12)
    assert dates[1] == date(2025, 2, 28)
    assert dates[-1] == date(2028, 2, 29)
