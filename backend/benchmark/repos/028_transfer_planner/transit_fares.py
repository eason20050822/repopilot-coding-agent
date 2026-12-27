from collections.abc import Mapping
from dataclasses import dataclass
from heapq import heappop, heappush
from math import inf


@dataclass(frozen=True)
class Ride:
    origin: str
    destination: str
    cents: int

    def __post_init__(self) -> None:
        if self.cents < 0:
            raise ValueError("fare must be nonnegative")


def cheapest_fare(
    departures: Mapping[str, list[Ride]], start: str, end: str, ride_limit: int
) -> int | None:
    queue = [(0, start, 0)]
    best = {start: 0}

    while queue:
        cost, stop, rides = heappop(queue)
        if cost > best[stop]:
            continue
        if stop == end:
            return cost
        if rides == ride_limit:
            continue

        for ride in departures.get(stop, []):
            total = cost + ride.cents
            if total < best.get(ride.destination, inf):
                best[ride.destination] = total
                heappush(queue, (total, ride.destination, rides + 1))
    return None
