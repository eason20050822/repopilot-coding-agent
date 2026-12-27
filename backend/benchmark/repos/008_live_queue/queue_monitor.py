from collections.abc import Sequence


class QueueMonitor:
    def __init__(self, jobs: Sequence[str]):
        self._jobs = jobs

    def pending(self) -> int:
        return len(self._jobs)

    def preview(self, limit: int = 3) -> tuple[str, ...]:
        if limit < 0:
            raise ValueError("negative preview length")
        return tuple(self._jobs[:limit])

    def next_job(self) -> str | None:
        return self._jobs[0] if self._jobs else None
