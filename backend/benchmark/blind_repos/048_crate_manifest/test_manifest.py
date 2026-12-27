import pytest

from manifest import Crate, read_manifest


def test_color_variant_in_name():
    rows = read_manifest('H5|"Headset | Blue"|left shelf|3')
    assert rows == [Crate("H5", "Headset | Blue", "left shelf", 3)]


def test_inches_in_notes():
    rows = read_manifest('R2|Wheel|"12"" rim"|4')
    assert rows[0].note == '12" rim'


def test_empty_note_and_padding():
    rows = read_manifest(" AB | Bottle |  | 2 ")
    assert rows == [Crate("AB", "Bottle", "", 2)]


def test_quoted_spaces_preserved():
    assert read_manifest('L|Light|"  indoor  "|1')[0].note == "  indoor  "


def test_missing_value_reported_by_line_number():
    with pytest.raises(ValueError, match="line 3"):
        read_manifest("A|Fan||3\n\nB|Door|1")


def test_unclosed_quotes():
    with pytest.raises(ValueError, match="line 1"):
        read_manifest('A|"Fan|small|3')


def test_plain_rows_stay_in_input_order():
    rows = read_manifest("Z|Zen||2\nA|Ace||3")
    assert [crate.code for crate in rows] == ["Z", "A"]
