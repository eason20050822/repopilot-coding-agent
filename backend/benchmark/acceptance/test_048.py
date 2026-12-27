import pytest
from manifest import Crate, read_manifest


def test_quoted_columns_with_both_kinds_of_punctuation():
    text = '"B|5"|"Cup ""XL"" | orange"|" | "|2\nA|Plate|""|1'
    assert read_manifest(text) == [
        Crate("B|5", 'Cup "XL" | orange', " | ", 2),
        Crate("A", "Plate", "", 1),
    ]


def test_extra_column_and_broken_quote_remain_invalid():
    for invalid in ('B|"Box"|x|2|more', 'B|Box|"test""|1'):
        with pytest.raises(ValueError, match="line 2"):
            read_manifest("H|Handle||1\n" + invalid)
