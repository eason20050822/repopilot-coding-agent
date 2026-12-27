from collections.abc import Iterator
from datetime import date, timedelta


def dates_in_period(start: date, finish: date) -> Iterator[date]:
    if finish < start:
        raise ValueError("Inverted payroll period")
    span = (finish - start).days
    for offset in range(span):
        yield start + timedelta(days=offset)


def working_days(start: date, finish: date, closures: set[date]) -> list[date]:
    days = []
    for day in dates_in_period(start, finish):
        if day.weekday() >= 5:
            continue
        if day not in closures:
            days.append(day)
    return days
