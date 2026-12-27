from hours import weekly_minutes
from schedule import Shift


def test_multiple_overnights_and_separate_daytime_windows():
    roster = [
        Shift(4, 1350, 90),
        Shift(4, 1380, 120),
        Shift(5, 60, 180),
        Shift(5, 240, 270),
        Shift(5, 1410, 10),
    ]
    assert weekly_minutes(iter(roster)) == [0, 0, 0, 0, 90, 240, 10]


def test_same_day_opening_shift_is_not_absorbed_by_late_shift():
    assert weekly_minutes([Shift(0, 0, 40), Shift(0, 1400, 40)]) == [80, 40, 0, 0, 0, 0, 0]
