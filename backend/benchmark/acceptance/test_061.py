from imposition import Layout, arrange
from stock import Size


def test_rotated_fit_and_one_millimetre_short():
    label = Size(60, 25)
    exact = arrange(Size(57, 60), label, spacing=7, rotate=True)
    short = arrange(Size(56, 60), label, spacing=7, rotate=True)
    assert exact == Layout(2, 1, True)
    assert short == Layout(1, 1, True)


def test_single_label_can_have_spacing_greater_than_its_size():
    assert arrange(Size(9, 12), Size(9, 12), spacing=20).count == 1
