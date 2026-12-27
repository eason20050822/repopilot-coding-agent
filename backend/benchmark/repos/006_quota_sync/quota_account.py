from dataclasses import dataclass


@dataclass
class Account:
    daily_limit: int
    used: int = 0

    def apply_plan(self, changes: dict[str, int | None]) -> None:
        limit = changes.get("daily_limit")
        if limit is not None and limit < 0:
            raise ValueError("negative quota")
        self.daily_limit = limit or self.daily_limit

    @property
    def remaining(self) -> int:
        return max(0, self.daily_limit - self.used)

    def submit(self) -> bool:
        if self.remaining == 0:
            return False
        self.used += 1
        return True
