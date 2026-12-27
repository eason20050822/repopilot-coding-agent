from dataclasses import dataclass


@dataclass(frozen=True)
class Size:
    width: int
    height: int

    def __post_init__(self):
        if min(self.width, self.height) <= 0:
            raise ValueError("dimensions must be positive")

    def inset(self, margin):
        if margin < 0:
            raise ValueError("negative print margin")
        return Size(self.width - 2 * margin, self.height - 2 * margin)

    def rotated(self):
        return Size(self.height, self.width)
