from dataclasses import dataclass


def code(value):
    canonical = value.strip().upper()
    if not canonical:
        raise ValueError("missing stop or line")
    return canonical


@dataclass(frozen=True, order=True)
class Departure:
    minute: int
    destination: str

    def __post_init__(self):
        if not 0 <= self.minute < 1440:
            raise ValueError("invalid departure time")


def schedule(rows):
    return tuple(sorted(Departure(int(minute), name.strip()) for minute, name in rows))
