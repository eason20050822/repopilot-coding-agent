import pytest

from hours import daily_minutes, weekly_minutes
from schedule import Shift


def test_weekend_closing_shift():
    assert weekly_minutes([Shift(6, 1320, 120)]) == [120, 0, 0, 0, 0, 0, 120]


def test_morning_handover():
    roster = [Shift(2, 1200, 180), Shift(3, 120, 300)]
    assert daily_minutes(roster, 3) == 300


def test_contained_and_adjacent_shifts():
    shifts = [Shift(1, 720, 800), Shift(1, 480, 720), Shift(1, 500, 530)]
    assert daily_minutes(shifts, 1) == 320


def test_end_at_midnight():
    assert weekly_minutes([Shift(5, 1380, 0)]) == [0, 0, 0, 0, 0, 60, 0]


def test_closed_depot():
    assert weekly_minutes([]) == [0] * 7


def test_invalid_shift():
    with pytest.raises(ValueError):
        Shift(1, 530, 530)
