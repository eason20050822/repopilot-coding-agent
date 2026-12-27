import pytest

from meeting_plan import Meeting, minimum_rooms


def test_reuse_between_adjacent_slots():
    slots = [Meeting("north", 30, 30), Meeting("north", 60, 15)]
    assert minimum_rooms(slots) == {"north": 1}


def test_simultaneous_handovers():
    slots = [Meeting("east", 40, 10), Meeting("east", 20, 20)] * 3
    assert minimum_rooms(slots) == {"east": 3}


def test_overlap_survives_handover():
    slots = [Meeting("hall", 10, 30), Meeting("hall", 30, 30), Meeting("hall", 40, 5)]
    assert minimum_rooms(slots) == {"hall": 2}


def test_independent_sites():
    slots = [Meeting("east", 1, 15), Meeting("west", 1, 10), Meeting("east", 3, 10)]
    assert minimum_rooms(slots) == {"east": 2, "west": 1}


def test_room_count_falls_in_a_gap():
    slots = [Meeting("north", 45, 15), Meeting("north", 0, 20)]
    assert minimum_rooms(slots) == {"north": 1}


def test_empty_plan():
    assert minimum_rooms([]) == {}


def test_invalid_booking():
    with pytest.raises(ValueError):
        minimum_rooms([Meeting("n", 4, 0)])
