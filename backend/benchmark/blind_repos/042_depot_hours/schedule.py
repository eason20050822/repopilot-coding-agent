from dataclasses import dataclass


DAY = 24 * 60


@dataclass(frozen=True)
class Shift:
    weekday: int
    start: int
    end: int

    def __post_init__(self):
        if not 0 <= self.weekday < 7:
            raise ValueError("weekday must be Monday (0) through Sunday (6)")
        if not 0 <= self.start < DAY or not 0 <= self.end <= DAY:
            raise ValueError("time outside a day")
        if self.start == self.end:
            raise ValueError("empty shift")


def staffed_intervals(shifts, weekday):
    for shift in shifts:
        if shift.weekday != weekday:
            continue
        if shift.end > shift.start:
            yield shift.start, shift.end
        else:
            yield shift.start, DAY
            if shift.end:
                yield 0, shift.end
