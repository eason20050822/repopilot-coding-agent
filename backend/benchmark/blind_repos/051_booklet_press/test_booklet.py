import pytest

from booklet import prepare
from press import Sheet


def test_empty_job():
    assert prepare(0) == []


def test_cover_only():
    assert prepare(1) == [[Sheet((None, 1), (None, None))]]


def test_padded_inner_sheet():
    assert prepare(5) == [[Sheet((None, 1), (2, None)), Sheet((None, 3), (4, 5))]]


def test_two_complete_sheets():
    assert prepare(8) == [[Sheet((8, 1), (2, 7)), Sheet((6, 3), (4, 5))]]


def test_section_capacity_and_numbering():
    sections = prepare(7, sheets_per_section=1)
    assert sections == [[Sheet((4, 1), (2, 3))], [Sheet((None, 5), (6, 7))]]


def test_invalid_section_size():
    with pytest.raises(ValueError):
        prepare(5, sheets_per_section=0)


def test_negative_page_count():
    with pytest.raises(ValueError):
        prepare(-2)
