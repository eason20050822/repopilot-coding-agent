import pytest

from keyword_index import KeywordIndex
from keyword_text import Match


def test_german_spellings_share_first_display_form():
    index = KeywordIndex()
    index.add("Straße", 7)
    index.add("STRASSE", 2)
    assert index.search("strasse") == Match("Straße", (2, 7))


def test_final_sigma():
    index = KeywordIndex()
    index.add("φως", 9)
    assert index.search("φωσ") == Match("φως", (9,))


def test_composed_accent_matches_but_ascii_does_not():
    index = KeywordIndex()
    index.add("Café", 4)
    assert index.search("Cafe\u0301") == Match("Café", (4,))
    assert index.search("Cafe") is None


def test_duplicate_record_preserves_first_label():
    index = KeywordIndex()
    index.add("New Year", 8)
    index.add(" NEW    YEAR ", 8)
    assert index.search("new year") == Match("New Year", (8,))


def test_empty_label():
    with pytest.raises(ValueError):
        KeywordIndex().add("   ", 1)
