from dataclasses import dataclass


@dataclass(frozen=True)
class Selection:
    start: int
    stop: int
    mode: str

    def extract(self, lines: list[str]) -> list[str]:
        if self.mode == "batch":
            return lines[self.start : self.stop]
        if self.mode == "review":
            return lines[self.start : self.stop]
        raise ValueError(f"Unsupported export mode {self.mode}")
