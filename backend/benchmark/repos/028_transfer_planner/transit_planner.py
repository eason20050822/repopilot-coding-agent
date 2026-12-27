from collections import defaultdict
from collections.abc import Iterable

from transit_fares import Ride, cheapest_fare


class TransitPlanner:
    def __init__(self, rides: Iterable[Ride]):
        self.departures: dict[str, list[Ride]] = defaultdict(list)
        for ride in rides:
            self.departures[ride.origin].append(ride)

    def quote(self, origin: str, destination: str, max_transfers: int) -> int | None:
        """Quote a one-way fare in cents, or None for an unreachable stop."""
        if max_transfers < 0:
            raise ValueError("transfer limit cannot be negative")
        if origin == destination:
            return 0
        return cheapest_fare(self.departures, origin, destination, max_transfers + 1)
