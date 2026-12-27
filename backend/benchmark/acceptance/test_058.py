import pytest
from cards import Card, import_card


def test_multiple_quoted_values_in_one_accession():
    record = 'PA-825 | maker="A; B"; title="  ""Step""; x=y  "; year="ca. 1910"'
    assert import_card(record) == Card("PA-825", '  "Step"; x=y  ', "A; B", "ca. 1910")


def test_escaped_quote_at_end_of_title():
    card = import_card('IN-490|title="He said ""Yes""";maker=""')
    assert card == Card("IN-490", 'He said "Yes"', "", "")


def test_unclosed_quoted_field_with_a_separator():
    with pytest.raises(ValueError):
        import_card('IN-496|maker="N; title=River')
