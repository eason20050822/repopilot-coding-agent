from collections import defaultdict
from dataclasses import dataclass

from occupancy import peak_occupancy


@dataclass(frozen=True)
class Meeting:
    site: str
    start_minute: int
    duration: int

    def window(self) -> tuple[int, int]:
        return self.start_minute, self.start_minute + self.duration


def minimum_rooms(meetings: list[Meeting]) -> dict[str, int]:
    by_site = defaultdict(list)
    for meeting in meetings:
        by_site[meeting.site].append(meeting.window())
    return {site: peak_occupancy(windows) for site, windows in by_site.items()}
