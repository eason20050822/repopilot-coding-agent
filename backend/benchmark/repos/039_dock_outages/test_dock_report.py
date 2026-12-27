import pytest

from dock_report import build_outage_report


def closure(dock, start, end):
    return {"dock": dock, "start": "2025-06-09T" + start, "end": "2025-06-09T" + end}


def entry(dock, start, minutes):
    return {"dock": dock, "start": "2025-06-09T" + start, "minutes": minutes}


def test_overlapping_closures_with_another_dock_in_between():
    feed = [
        closure("B", "09:00", "11:00"),
        closure("A", "08:30", "09:30"),
        closure(" b ", "08:00", "10:00"),
    ]
    assert build_outage_report(feed) == [entry("B", "08:00", 180), entry("A", "08:30", 60)]


def test_adjacent_closures_on_two_busy_docks():
    feed = [
        closure("B", "07:30", "08:30"),
        closure("A", "07:00", "08:00"),
        closure("B", "08:30", "09:30"),
        closure("A", "08:00", "09:00"),
        closure("A", "10:00", "10:30"),
    ]
    assert build_outage_report(iter(feed)) == [
        entry("A", "07:00", 120),
        entry("B", "07:30", 120),
        entry("A", "10:00", 30),
    ]


def test_nested_closure_does_not_shorten_a_longer_one():
    feed = [
        closure("A", "10:00", "12:00"),
        closure("A", "10:15", "10:30"),
        closure("A", "11:30", "13:00"),
    ]
    assert build_outage_report(feed) == [entry("A", "10:00", 180)]


def test_separate_closures_stay_in_dispatch_order():
    feed = [
        closure("C", "11:00", "11:30"),
        closure("A", "11:00", "11:45"),
        closure("C", "07:00", "08:00"),
    ]
    assert build_outage_report(feed) == [
        entry("C", "07:00", 60),
        entry("A", "11:00", 45),
        entry("C", "11:00", 30),
    ]


def test_duplicate_feed_rows_count_once():
    row = closure("D", "14:00", "15:30")
    assert build_outage_report([row, row]) == [entry("D", "14:00", 90)]


def test_empty_feed():
    assert build_outage_report([]) == []


def test_reversed_closure_is_invalid():
    with pytest.raises(ValueError):
        build_outage_report([closure("D", "23:00", "22:00")])
