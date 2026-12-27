from dataclasses import dataclass


@dataclass(frozen=True)
class Row:
    name: str
    width: int
    sold: frozenset[int] = frozenset()
    aisles_after: frozenset[int] = frozenset()

    def __post_init__(self):
        if self.width < 1 or not self.name:
            raise ValueError("invalid row")
        if any(n < 1 or n > self.width for n in self.sold):
            raise ValueError("unknown seat")
        if any(n < 1 or n >= self.width for n in self.aisles_after):
            raise ValueError("invalid aisle position")

    def available(self) -> list[int]:
        return [n for n in range(1, self.width + 1) if n not in self.sold]
