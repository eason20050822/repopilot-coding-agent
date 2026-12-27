from calendar import monthrange
from datetime import date


def shift_month(day: date, count: int) -> date:
    """Move by calendar months, clamping days outside the destination month."""
    year_offset, index = divmod(day.month - 1 + count, 12)
    year = day.year + year_offset
    month = index + 1
    last = monthrange(year, month)[1]
    return date(year, month, min(day.day, last))
