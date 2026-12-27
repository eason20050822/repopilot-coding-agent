from collections.abc import Iterable
from dataclasses import dataclass

from time_bins import Clock


@dataclass(frozen=True)
class Reading:
    timestamp_ns: int
    amplitude: float


def summarize_capture(
    clock: Clock, samples: Iterable[Reading]
) -> list[tuple[int, float]]:
    peaks: dict[int, float] = {}
    for sample in samples:
        index = clock.bin_index(sample.timestamp_ns)
        value = abs(sample.amplitude)
        peaks[index] = max(peaks.get(index, 0.0), value)
    return [(clock.bin_start(index), peaks[index]) for index in sorted(peaks)]
