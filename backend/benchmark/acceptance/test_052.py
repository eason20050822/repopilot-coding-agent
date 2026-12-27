from booking import recommend
from layout import Row


def test_sold_gaps_and_an_aisle_on_same_row():
    row = Row("Stalls", 12, frozenset({2, 3, 6, 7, 10, 11}), frozenset({5}))
    assert recommend([row], 2) == ("Stalls", (4, 5))


def test_no_three_adjacent_open_seats():
    row = Row("Balcony", 6, sold=frozenset({3, 4}))
    assert recommend([row], 3) is None


def test_single_before_aisle():
    row = Row("D", 5, aisles_after=frozenset({3}))
    assert recommend([row], 1) == ("D", (3,))
