import pytest

from cards import Card, import_card


def test_title_with_semicolon():
    card = import_card('GS-204 | title="Light; Shadow"; maker=I. Sun; year=1973')
    assert card == Card("GS-204", "Light; Shadow", "I. Sun", "1973")


def test_quoted_word_in_title():
    card = import_card('TW-120|title="The ""Blue"" Room"; maker=K. Tan')
    assert card.title == 'The "Blue" Room'
    assert card.maker == "K. Tan"


def test_equal_sign_and_spaces_inside_quotes():
    card = import_card('MT-201 | title = "  x = y  " ; Year = c. 1920')
    assert card == Card("MT-201", "  x = y  ", "Unknown", "c. 1920")


def test_unquoted_defaults_and_unicode():
    assert import_card("SC-1411 | TITLE = 晨雾 ") == Card("SC-1411", "晨雾", "Unknown", "")


def test_field_order_is_flexible():
    card = import_card("OP-101| Year=2010;maker=H. Lee; title=A=B")
    assert card == Card("OP-101", "A=B", "H. Lee", "2010")


def test_unfinished_value():
    with pytest.raises(ValueError):
        import_card('XT-988|title="Night sky')


def test_duplicate_is_not_a_replacement():
    with pytest.raises(ValueError):
        import_card("RT-155|Title=First;title=Second")


def test_accession_required():
    with pytest.raises(ValueError):
        import_card("untagged|title=Still life")


def test_missing_title():
    with pytest.raises(ValueError):
        import_card('RT-155|maker=K;title="   "')
