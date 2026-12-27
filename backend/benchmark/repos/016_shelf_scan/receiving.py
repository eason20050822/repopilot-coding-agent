from collections import Counter
from dataclasses import dataclass

from shelf_label import Shelf, decode_label


@dataclass
class Receipt:
    quantities: dict[str, int]
    rejected: list[int]


def receive_batch(scans: list[tuple[str, int]]) -> Receipt:
    totals: Counter[Shelf] = Counter()
    rejected = []
    for index, (label, units) in enumerate(scans):
        try:
            shelf = decode_label(label)
            if units <= 0:
                raise ValueError("Expected a positive quantity")
        except ValueError:
            rejected.append(index)
            continue
        totals[shelf] += units
    return Receipt({s.label(): totals[s] for s in sorted(totals)}, rejected)
