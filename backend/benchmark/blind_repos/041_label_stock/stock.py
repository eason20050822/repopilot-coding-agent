from dataclasses import dataclass


@dataclass(frozen=True)
class Strip:
    length: int
    leader: int = 0
    trailer: int = 0

    def __post_init__(self):
        if min(self.length, self.leader, self.trailer) < 0:
            raise ValueError("negative strip dimension")

    @property
    def printable(self):
        return max(0, self.length - self.leader - self.trailer)


@dataclass(frozen=True)
class Label:
    width: int
    gap: int

    def __post_init__(self):
        if self.width <= 0 or self.gap < 0:
            raise ValueError("invalid label dimensions")
