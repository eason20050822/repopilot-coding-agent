from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from meter_lines import iter_lines


@dataclass(frozen=True)
class Reading:
    meter: str
    watts: int


def parse_reading(row: str) -> Reading:
    name, sep, value = row.partition("\t")
    if not sep or not name.strip():
        raise ValueError("expected a meter label and power in watts")
    return Reading(name.strip(), int(value))


def iter_readings(chunks: Iterable[bytes]) -> Iterator[Reading]:
    """Read rows from a live export, ignoring comments and blank lines."""
    for number, row in enumerate(iter_lines(chunks), 1):
        if not row.strip() or row.startswith("#"):
            continue
        try:
            reading = parse_reading(row)
        except ValueError as exc:
            raise ValueError(f"invalid meter row {number}") from exc
        yield reading
