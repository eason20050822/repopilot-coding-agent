from datetime import date

import pytest

from rental_calendar import RentalCalendar
from rental_ledger import Rental


def june(day):
    return date(2025, 6, day)


def calendar(*bookings):
    return RentalCalendar({"camera": 10, "tripod": 3}, bookings)


def test_no_bookings_for_this_item():
    desk = calendar(Rental("tripod", june(1), june(9), 3))
    assert desk.available("camera", june(3), june(8)) == 10


def test_overlap_inside_a_longer_rental():
    desk = calendar(
        Rental("camera", june(1), june(12), 2),
        Rental("camera", june(4), june(8), 5),
    )
    assert desk.available("camera", june(3), june(10)) == 3


def test_same_day_handover_in_either_import_order():
    early = Rental("camera", june(1), june(6), 6)
    late = Rental("camera", june(6), june(10), 4)
    for desk in (calendar(early, late), calendar(late, early)):
        assert desk.available("camera", june(2), june(9)) == 4


def test_multiple_pickups_and_returns_with_ongoing_rental():
    desk = calendar(
        Rental("camera", june(5), june(8), 3),
        Rental("camera", june(2), june(5), 2),
        Rental("camera", june(5), june(6), 1),
        Rental("camera", june(4), june(5), 3),
        Rental("camera", june(1), june(9), 2),
    )
    assert desk.available("camera", june(1), june(9)) == 3


def test_bookings_touching_only_the_query_endpoints():
    desk = calendar(
        Rental("camera", june(1), june(3), 8),
        Rental("camera", june(7), june(9), 7),
    )
    assert desk.available("camera", june(3), june(7)) == 10


def test_empty_query_rejected():
    with pytest.raises(ValueError):
        calendar().available("camera", june(3), june(3))
