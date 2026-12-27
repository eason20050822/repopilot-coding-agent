from dataclasses import dataclass


@dataclass(frozen=True)
class Reading:
    minute: int
    display: int


class MeterLog:
    def __init__(self, capacity, samples):
        if capacity <= 0:
            raise ValueError("invalid register capacity")
        self.capacity = capacity
        self.samples = tuple(samples)
        if any(not 0 <= sample.display < capacity for sample in self.samples):
            raise ValueError("reading outside register range")
        if any(a.minute >= b.minute for a, b in self.intervals()):
            raise ValueError("sample times must increase")

    def intervals(self):
        return zip(self.samples, self.samples[1:])
