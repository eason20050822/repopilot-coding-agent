from fractions import Fraction

import pytest

from consumption import volume
from meter_log import MeterLog, Reading


def test_partial_rollover():
    log = MeterLog(1000, [Reading(0, 990), Reading(20, 10)])
    assert volume(log, 0, 10) == 10
    assert volume(log, 10, 20) == 10


def test_adjacent_reports_reconcile():
    log = MeterLog(100, [Reading(0, 90), Reading(9, 5), Reading(12, 11)])
    assert volume(log, 0, 4) + volume(log, 4, 12) == volume(log, 0, 12)


def test_entire_cycle_boundary():
    log = MeterLog(100, [Reading(3, 94), Reading(8, 1)])
    assert volume(log, 3, 8) == 7


def test_uneven_intervals_keep_fractional_units():
    log = MeterLog(100, [Reading(2, 6), Reading(5, 8), Reading(7, 12)])
    assert volume(log, 3, 6) == Fraction(10, 3)


def test_clips_outside_readings_and_skips_idle_minutes():
    log = MeterLog(100, [Reading(2, 8), Reading(6, 8), Reading(10, 11)])
    assert volume(log, -30, 40) == 3
    assert volume(log, 10, 22) == 0
    assert volume(log, 5, 5) == 0


def test_single_reading_gives_no_usage():
    assert volume(MeterLog(20, [Reading(1, 5)]), 0, 6) == 0


def test_invalid_input():
    with pytest.raises(ValueError):
        MeterLog(10, [Reading(0, 3), Reading(0, 4)])
    with pytest.raises(ValueError):
        MeterLog(10, [Reading(0, 10)])
    with pytest.raises(ValueError):
        volume(MeterLog(20, []), 2, 1)
