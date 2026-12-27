from fractions import Fraction

from consumption import volume
from meter_log import MeterLog, Reading


def test_multiple_periods_with_rollovers_at_both_ends():
    log = MeterLog(50, [Reading(0, 48), Reading(6, 3), Reading(12, 49), Reading(16, 2)])
    assert volume(log, 4, 13) == Fraction(5, 3) + 46 + Fraction(3, 4)
    assert volume(log, 1, 3) == Fraction(5, 3)
    assert volume(log, 0, 16) == 54
