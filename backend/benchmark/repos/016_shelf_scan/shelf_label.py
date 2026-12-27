import re
from dataclasses import dataclass


_SHELF = re.compile(r"(?P<aisle>[A-Z]{2})-(?P<position>[0-9]{4})")


@dataclass(frozen=True, order=True)
class Shelf:
    aisle: str
    position: int

    def label(self) -> str:
        return f"{self.aisle}-{self.position:04d}"


def decode_label(raw: str) -> Shelf:
    found = _SHELF.match(raw)
    if found is None:
        raise ValueError("Unrecognized shelf")
    return Shelf(found["aisle"], int(found["position"]))
