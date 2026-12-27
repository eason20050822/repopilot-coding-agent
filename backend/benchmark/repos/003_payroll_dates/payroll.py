from dataclasses import dataclass
from datetime import date

from workdays import working_days


@dataclass(frozen=True)
class Contract:
    start: date
    end: date

    def __post_init__(self) -> None:
        if self.end < self.start:
            raise ValueError("Inverted contract")


def payable_days(contract: Contract, start: date, end: date, closures: set[date]) -> int:
    if start > end:
        raise ValueError("Invalid date range")
    first = max(start, contract.start)
    last = min(end, contract.end)
    if last < first:
        return 0
    return len(working_days(first, last, closures))
