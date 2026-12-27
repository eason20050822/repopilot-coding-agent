from dataclasses import dataclass


@dataclass
class Manifest:
    capacity: int
    adults: int = 0
    children: int = 0

    @property
    def occupied(self) -> int:
        return self.adults + self.children

    def register(self, adults: int, children: int) -> None:
        if adults < 0 or children < 0:
            raise ValueError("passenger count must be nonnegative")
        if self.occupied + adults + children > self.capacity:
            raise OverflowError("flight full")
        self.adults += adults
        self.children += children
