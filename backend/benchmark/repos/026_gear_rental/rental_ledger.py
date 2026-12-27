from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class Rental:
    item: str
    pickup: date
    due: date
    units: int

    def __post_init__(self) -> None:
        if self.pickup >= self.due:
            raise ValueError("return date must follow pickup")
        if self.units < 1:
            raise ValueError("a rental must include at least one unit")


def peak_usage(rentals: Iterable[Rental], start: date, stop: date) -> int:
    events = []
    for rental in rentals:
        begin = max(start, rental.pickup)
        end = min(stop, rental.due)
        if begin < end:
            events.append((begin, rental.units))
            events.append((end, -rental.units))

    events.sort(key=lambda event: event[0])
    current = peak = 0
    for _, change in events:
        current += change
        peak = max(peak, current)
    return peak
