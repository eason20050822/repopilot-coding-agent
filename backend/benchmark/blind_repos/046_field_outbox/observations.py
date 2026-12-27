from dataclasses import dataclass


@dataclass(frozen=True)
class Observation:
    site: str
    count: int

    def __post_init__(self):
        if not self.site.strip() or self.count < 0:
            raise ValueError("invalid observation")

    def record(self):
        return {"site": self.site.strip(), "count": self.count}


def encode_batch(observations):
    return [entry.record() for entry in observations]
