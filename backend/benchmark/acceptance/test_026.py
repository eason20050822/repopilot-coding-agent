from datetime import date
from itertools import permutations

from rental_calendar import Rental, RentalCalendar


def test_permutations_and_clips_match_day_by_day_occupancy():
    days = [date(2026, 8, n) for n in range(1, 9)]
    spans = [(0, 3, 4), (2, 3, 1), (3, 6, 2), (3, 4, 3), (4, 7, 4)]
    expected = [sum(q for left, right, q in spans if left <= i < right) for i in range(7)]
    for order in permutations(spans):
        calendar = RentalCalendar(
            {"a": 10}, [Rental("a", days[a], days[b], q) for a, b, q in order]
        )
        for start in range(7):
            for end in range(start + 1, 8):
                assert calendar.available("a", days[start], days[end]) == 10 - max(
                    expected[start:end]
                )
