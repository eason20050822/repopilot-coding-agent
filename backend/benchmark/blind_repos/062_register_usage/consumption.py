from fractions import Fraction

from meter_log import MeterLog


def volume(log: MeterLog, start: int, end: int) -> Fraction:
    """Estimate units used over the part of the report covered by readings."""
    if end < start:
        raise ValueError("reversed report period")
    total = Fraction(0)
    for first, last in log.intervals():
        covered = min(end, last.minute) - max(start, first.minute)
        if covered <= 0:
            continue
        fraction = Fraction(covered, last.minute - first.minute)
        used = (last.display - first.display) * fraction
        if used < 0:
            used += log.capacity
        total += used
    return total
