from catalog import browse
from specimens import Specimen


def test_ties_across_pages_in_both_directions():
    records = [
        Specimen("K8", "sand", None),
        Specimen("Q1", "Quartz", 3),
        Specimen("J9", "Clay", 3),
        Specimen("K4", "agate", None),
        Specimen("J1", " clay ", 3),
        Specimen("P6", "Silt", 0),
        Specimen("K3", "Agate", None),
    ]
    for heaviest, expected in [
        (True, ["J1", "J9", "Q1", "P6", "K3", "K4", "K8"]),
        (False, ["P6", "J1", "J9", "Q1", "K3", "K4", "K8"]),
    ]:
        actual = []
        for page in range(1, 5):
            batch = browse(iter(records), page=page, size=2, heaviest=heaviest)
            actual.extend(item.accession for item in batch)
        assert actual == expected
