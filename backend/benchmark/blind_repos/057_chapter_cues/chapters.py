from collections.abc import Iterable
from dataclasses import dataclass

from timecode import milliseconds


@dataclass(frozen=True)
class Chapter:
    title: str
    start: int
    end: int


def chapters(lines: Iterable[str], duration_ms: int) -> list[Chapter]:
    markers = []
    for line in lines:
        if not line.strip():
            continue
        stamp, title = line.strip().split(maxsplit=1)
        position = milliseconds(stamp)
        if position >= duration_ms:
            raise ValueError("cue outside recording")
        if markers and position <= markers[-1][0]:
            raise ValueError("cues must be strictly increasing")
        markers.append((position, title))
    ends = [start for start, _ in markers[1:]] + [duration_ms]
    return [Chapter(title, start, end) for (start, title), end in zip(markers, ends)]
