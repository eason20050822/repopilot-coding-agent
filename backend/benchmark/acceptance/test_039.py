from datetime import datetime, timedelta
from itertools import groupby
from random import Random

from dock_windows import Closure, consolidate


def test_minutes_covered_equal_a_discrete_oracle_after_reordering():
    base = datetime(2026, 1, 1)
    rng = Random(732)

    def at(minute):
        return base + timedelta(minutes=minute)

    for _ in range(24):
        occupied = {d: set() for d in "xyz"}
        inputs = []
        for _ in range(30):
            dock = rng.choice("xyz")
            start = rng.randrange(36)
            end = start + rng.randint(1, 9)
            occupied[dock].update(range(start, end))
            inputs.append(Closure(dock, at(start), at(end)))
        expected = []
        for dock, minutes in occupied.items():
            for _, run in groupby(enumerate(sorted(minutes)), key=lambda t: t[1] - t[0]):
                values = [m for _, m in run]
                expected.append(Closure(dock, at(values[0]), at(values[-1] + 1)))
        assert consolidate(reversed(inputs)) == sorted(expected, key=lambda c: (c.start, c.dock))
