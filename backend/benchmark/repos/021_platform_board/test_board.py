from datetime import datetime

import pytest
from platform_slots import Slot
from station_display import departure_board, display_lines


def at(minute):
    return datetime(2025, 7, 1, 12, minute)


MORNING = Slot("G3", 8, at(10), at(20))
NOON = Slot("G5", 8, at(20), at(35))


def test_handover_to_next_service():
    assert departure_board([MORNING, NOON], at(20)) == {8: ["G5"]}


def test_empty_after_last_train():
    assert departure_board([NOON], at(35)) == {}


def test_visible_from_first_minute():
    assert departure_board([MORNING], at(10)) == {8: ["G3"]}


def test_no_early_display():
    assert departure_board([NOON], at(19)) == {}


def test_canceled_service_never_shown():
    canceled = Slot("S6", 1, at(5), at(30), canceled=True)
    assert departure_board([MORNING, canceled], at(15)) == {8: ["G3"]}


def test_combined_board_preserves_platform_order():
    extra = Slot("R7", 2, at(5), at(45))
    assert display_lines(departure_board([MORNING, extra], at(15))) == ["02 R7", "08 G3"]


def test_invalid_slot():
    with pytest.raises(ValueError):
        Slot("D4", 1, at(10), at(10))
