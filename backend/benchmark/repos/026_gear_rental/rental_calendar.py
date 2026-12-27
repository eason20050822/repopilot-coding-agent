from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date

from rental_ledger import Rental, peak_usage


class RentalCalendar:
    def __init__(self, stock: Mapping[str, int], bookings: Iterable[Rental]):
        self.stock = dict(stock)
        self.by_item: dict[str, list[Rental]] = defaultdict(list)
        for booking in bookings:
            if booking.item not in self.stock:
                raise ValueError(f"unknown rental item: {booking.item}")
            self.by_item[booking.item].append(booking)

    def available(self, item: str, pickup: date, due: date) -> int:
        """Return how many units could be rented from pickup until return."""
        if pickup >= due:
            raise ValueError("empty rental period")
        capacity = self.stock[item]
        reserved = peak_usage(self.by_item.get(item, ()), pickup, due)
        return max(0, capacity - reserved)
