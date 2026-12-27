from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    cursor: int
    end: int
    size: int

    def __post_init__(self) -> None:
        if not 0 <= self.cursor <= self.end:
            raise ValueError("Cursor is outside snapshot")
        if self.size <= 0:
            raise ValueError("Page size must be positive")

    def page_count(self) -> int:
        remaining = self.end - self.cursor
        return remaining // self.size

    def bounds(self, index: int) -> tuple[int, int]:
        if not 0 <= index < self.page_count():
            raise IndexError(index)
        first = self.cursor + self.size * index
        stop = min(first + self.size, self.end)
        return first, stop
