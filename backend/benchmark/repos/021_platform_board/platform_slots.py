from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Slot:
    train: str
    platform: int
    start: datetime
    end: datetime
    canceled: bool = False

    def __post_init__(self) -> None:
        if self.start >= self.end:
            raise ValueError("Empty or reversed slot")

    def visible(self, instant: datetime) -> bool:
        if instant < self.start:
            return False
        if instant > self.end:
            return False
        return not self.canceled
