from dataclasses import dataclass


@dataclass(frozen=True)
class Clock:
    origin_ns: int
    period_ns: int

    def __post_init__(self) -> None:
        if self.period_ns <= 0:
            raise ValueError("Invalid period")

    def bin_index(self, at_ns: int) -> int:
        elapsed = at_ns - self.origin_ns
        return int(elapsed / self.period_ns)

    def bin_start(self, index: int) -> int:
        return self.origin_ns + index * self.period_ns
