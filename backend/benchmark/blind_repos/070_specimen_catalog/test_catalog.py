import pytest

from catalog import browse
from specimens import Specimen


def codes(records):
    return [record.accession for record in records]


def test_heaviest_first_keeps_unweighed_at_end():
    records = [Specimen("A", "Peat", 0), Specimen("B", "Salt", None), Specimen("C", "Clay", 9)]
    assert codes(browse(records, heaviest=True)) == ["C", "A", "B"]


def test_heaviest_first_keeps_alphabetical_ties():
    records = [
        Specimen("M3", "mica", 12),
        Specimen("M1", "Mica", 12),
        Specimen("B2", "basalt", 12),
    ]
    assert codes(browse(records, heaviest=True)) == ["B2", "M1", "M3"]


def test_lightest_first_places_zero_before_known_and_unknown():
    records = [
        Specimen("A", "A", None), Specimen("B", "B", 5),
        Specimen("C", "C", 0), Specimen("D", "D", None),
    ]
    assert codes(browse(records)) == ["C", "B", "A", "D"]


def test_ascending_name_order_ignores_padding_and_case():
    records = [Specimen("Z", " agate ", 2), Specimen("A", "Clay", 2)]
    assert codes(browse(records)) == ["Z", "A"]


def test_pagination_does_not_reorder_input():
    records = [Specimen(str(weight), "Rock", weight) for weight in [1, 8, 2, 4, 6]]
    assert codes(browse(records, heaviest=True, size=2, page=2)) == ["4", "2"]
    assert codes(records) == ["1", "8", "2", "4", "6"]
    assert browse(iter(records), size=2, page=4) == []


def test_input_validation():
    with pytest.raises(ValueError):
        browse([], page=0)
    with pytest.raises(ValueError):
        browse([], size=-1)
    with pytest.raises(ValueError):
        Specimen("A", "Quartz", -1)
