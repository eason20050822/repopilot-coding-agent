import pytest
from excerpt_export import Excerpt, export_excerpt, summary
from line_selection import Selection

TEXT = "red\r\nblue\r\ngreen\r\nyellow\r\n"


def test_review_captures_both_marked_lines():
    result = export_excerpt("colors", TEXT, Selection(1, 2, "review"))
    assert result == Excerpt("colors", "blue\ngreen", 2)


def test_review_of_single_last_line():
    result = export_excerpt("colors", TEXT, Selection(3, 3, "review"))
    assert result.content == "yellow"
    assert result.line_count == 1


def test_batch_still_omits_stop_line():
    result = export_excerpt("colors", TEXT, Selection(1, 2, "batch"))
    assert result == Excerpt("colors", "blue", 1)


def test_empty_batch():
    result = export_excerpt("colors", TEXT, Selection(0, 0, "batch"))
    assert result.content == ""
    assert summary(result) == "colors (0 lines)"


def test_batch_includes_entire_document():
    result = export_excerpt("colors", TEXT, Selection(0, 4, "batch"))
    assert result.content == "red\nblue\ngreen\nyellow"
    assert summary(result) == "colors (4 lines)"


def test_unsupported_export_mode():
    with pytest.raises(ValueError):
        export_excerpt("colors", TEXT, Selection(0, 1, "legacy"))
