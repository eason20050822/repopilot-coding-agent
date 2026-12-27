from datetime import date

from calendar_months import shift_month


def delivery_dates(start: date, count: int, *, every=1):
    """Return the requested number of deliveries including the start date."""
    if count < 0 or every < 1:
        raise ValueError("invalid delivery plan")
    dates = []
    current = start
    for index in range(count):
        if index:
            current = shift_month(current, every)
        dates.append(current)
    return dates


def upcoming(start, count, today, *, every=1):
    plan = delivery_dates(start, count, every=every)
    return [day for day in plan if day >= today]
