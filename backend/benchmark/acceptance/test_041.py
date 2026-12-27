from estimate import capacity, strips_required
from stock import Label, Strip


def test_shortest_possible_strip_with_margins():
    strip = Strip(21, leader=3, trailer=7)
    assert capacity(strip, Label(11, 6)) == 1


def test_unused_space_shorter_than_gap():
    label = Label(8, 7)
    assert capacity(Strip(42), label) == 3
    assert strips_required(13, Strip(42), label) == 5
    assert capacity(Strip(37), label) == 2
