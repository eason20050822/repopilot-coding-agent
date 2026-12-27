import pytest

from adjustments import seconds
from results import Result, standings


def test_short_time_credit():
    assert seconds("-00:45") == -45


def test_adjusted_result_changes_ranking():
    slow = Result("B", 620, ("-0:35", "+00:05"))
    fast = Result("A", 600)
    assert standings([fast, slow]) == [slow, fast]


def test_long_negative_correction():
    assert seconds(" -12:09 ") == -729


def test_positive_and_plain_entries():
    assert seconds("+00:07") == 7
    assert seconds("2:04") == 124
    assert seconds("123:59") == 7439


def test_invalid_entries():
    for entry in ("1:60", "1:2", "01:23 pm", "+:00", "1.5:00"):
        with pytest.raises(ValueError):
            seconds(entry)


def test_bib_breaks_tie():
    a = Result("11", 250, ("1:00",))
    b = Result("12", 310)
    assert standings([b, a]) == [a, b]


def test_negative_result_rejected():
    with pytest.raises(ValueError):
        Result("10", 5, ("-1:00",)).adjusted
