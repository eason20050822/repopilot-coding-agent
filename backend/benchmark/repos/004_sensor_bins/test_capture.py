import pytest

from capture import Reading, summarize_capture
from time_bins import Clock

CLOCK = Clock(100, 10)


def test_readings_on_both_sides_of_trigger():
    samples = [Reading(100, 1), Reading(99, 2), Reading(90, 3)]
    assert summarize_capture(CLOCK, samples) == [(90, 3), (100, 1)]


def test_earlier_negative_bin():
    assert CLOCK.bin_index(89) == -2


def test_exact_negative_boundary():
    assert CLOCK.bin_index(80) == -2


def test_large_precision():
    unit = Clock(0, 2)
    assert unit.bin_index(2**60 + 3) == 2**59 + 1


def test_largest_magnitude_out_of_order():
    samples = [Reading(117, 1.1), Reading(105, -2.2), Reading(109, 1.5)]
    assert summarize_capture(CLOCK, samples) == [(100, 2.2), (110, 1.1)]


def test_empty_recording():
    assert summarize_capture(CLOCK, []) == []


def test_invalid_period():
    with pytest.raises(ValueError):
        Clock(15, 0)
