from dataclasses import dataclass
from datetime import datetime
from typing import Iterable


@dataclass(frozen=True)
class Closure:
    dock: str
    start: datetime
    end: datetime

    def __post_init__(self):
        if self.end <= self.start:
            raise ValueError("closure must have positive duration")

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


def consolidate(closures: Iterable[Closure]) -> list[Closure]:
    windows = []
    for current in sorted(closures, key=lambda c: (c.start, c.dock)):
        if windows:
            last = windows[-1]
            if last.dock == current.dock and current.start <= last.end:
                windows[-1] = Closure(last.dock, last.start, max(last.end, current.end))
                continue
        windows.append(current)
    return windows
