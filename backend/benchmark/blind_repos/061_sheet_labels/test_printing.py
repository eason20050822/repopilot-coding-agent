import pytest

from imposition import Layout, arrange
from stock import Size


def test_three_labels_reach_right_edge():
    layout = arrange(Size(320, 60), Size(100, 60), spacing=10)
    assert layout == Layout(3, 1, False)


def test_margin_defines_printable_area():
    layout = arrange(Size(87, 87), Size(35, 35), margin=6, spacing=5)
    assert layout.count == 4


def test_no_space_between_labels():
    assert arrange(Size(90, 40), Size(30, 20)).count == 6


def test_sheet_too_narrow_even_with_rotation():
    assert arrange(Size(40, 180), Size(60, 50), rotate=True).count == 0


def test_rotation_is_optional():
    page = Size(60, 120)
    label = Size(80, 30)
    assert arrange(page, label).count == 0
    assert arrange(page, label, rotate=True) == Layout(2, 1, True)


def test_equal_yields_keep_upright():
    assert arrange(Size(60, 60), Size(30, 20), rotate=True).rotated is False


def test_reject_bad_spacing():
    with pytest.raises(ValueError):
        arrange(Size(60, 60), Size(30, 20), spacing=-1)
