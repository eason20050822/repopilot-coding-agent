import pytest

from booking import recommend
from layout import Row


def test_party_can_sit_right_up_to_aisle():
    row = Row("A", 8, aisles_after=frozenset({4}))
    assert recommend([row], 2) == ("A", (3, 4))


def test_skip_a_sold_seat_in_the_middle_of_the_row():
    row = Row("B", 7, sold=frozenset({4}))
    assert recommend([row], 2) == ("B", (2, 3))


def test_aisle_cannot_split_group():
    row = Row("F", 4, aisles_after=frozenset({2}))
    assert recommend([row], 3) is None


def test_row_priority_precedes_center_distance():
    first = Row("R", 5, sold=frozenset({1, 2, 3}))
    assert recommend([first, Row("S", 6)], 2) == ("R", (4, 5))


def test_three_in_the_middle():
    assert recommend([Row("D", 9)], 3) == ("D", (4, 5, 6))


def test_row_with_single_seats_is_skipped():
    first = Row("A", 5, sold=frozenset({2, 4}))
    assert recommend([first, Row("B", 3)], 3) == ("B", (1, 2, 3))


def test_oversized_party():
    assert recommend([Row("X", 5)], 6) is None


def test_party_size_must_be_positive():
    with pytest.raises(ValueError):
        recommend([Row("A", 2)], 0)
