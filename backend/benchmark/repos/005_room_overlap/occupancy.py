from collections.abc import Iterable


def occupancy_events(intervals: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    events = []
    for start, stop in intervals:
        if stop <= start:
            raise ValueError("Interval must have a positive duration")
        events.append((start, 1))
        events.append((stop, -1))
    return sorted(events, key=lambda event: (event[0], -event[1]))


def peak_occupancy(intervals: Iterable[tuple[int, int]]) -> int:
    active = peak = 0
    for _, change in occupancy_events(intervals):
        active += change
        peak = max(peak, active)
    return peak
