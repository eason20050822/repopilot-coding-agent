from collections.abc import Iterable

from specimens import Specimen


def browse(records: Iterable[Specimen], *, heaviest=False, page=1, size=25):
    """List a one-based page of the collection in weight order."""
    if page < 1 or size < 1:
        raise ValueError("invalid page or size")

    def sort_key(record):
        mass = record.mass_mg
        return mass is None, mass or 0, record.name_key

    ordered = sorted(records, key=sort_key, reverse=heaviest)
    start = (page - 1) * size
    return ordered[start:start + size]
