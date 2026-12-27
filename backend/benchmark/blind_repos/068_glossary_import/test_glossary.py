import pytest

from glossary import Glossary


def test_quoted_number_and_trailing_note():
    glossary = Glossary(['order, "Order #7, ""Rush""" # printed on parcels'])
    assert glossary.label("order") == 'Order #7, "Rush"'


def test_marker_at_start_of_text():
    glossary = Glossary(['label, "#1"'])
    assert glossary.label("label") == "#1"


def test_skip_whole_lines_and_strip_trailing_comments():
    glossary = Glossary([" # worksheet", "", "open, Open #verb", "close, Close#verb"])
    assert glossary.keys_for("") == ["close", "open"]
    assert glossary.label("open") == "Open"
    assert glossary.label("close") == "Close"


def test_escaped_quotes_and_commas():
    glossary = Glossary(['help, "Try ""Save"", then exit"'])
    assert glossary.label("help") == 'Try "Save", then exit'


def test_empty_value_overrides_fallback():
    glossary = Glossary(['hint, ""'])
    assert glossary.label("hint", "more") == ""
    assert glossary.label("title", "untitled") == "untitled"


def test_invalid_row_reports_line():
    for row in ('x, "unfinished', "x, one, two", "Bad key, x"):
        with pytest.raises(ValueError, match="line 2"):
            Glossary(["# heading", row])


def test_duplicate_label():
    with pytest.raises(ValueError, match="duplicate"):
        Glossary(["x, One", "x, Two"])
