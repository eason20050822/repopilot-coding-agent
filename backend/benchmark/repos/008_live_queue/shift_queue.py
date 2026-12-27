from queue_monitor import QueueMonitor


class ShiftQueue:
    def __init__(self):
        self._jobs: list[str] = []
        self.shift = 1

    def monitor(self) -> QueueMonitor:
        return QueueMonitor(self._jobs)

    def enqueue(self, name: str) -> None:
        if not name.strip():
            raise ValueError("missing job name")
        self._jobs.append(name.strip())

    def complete(self) -> str:
        return self._jobs.pop(0)

    def reset_queue(self) -> int:
        discarded = len(self._jobs)
        self._jobs = []
        self.shift += 1
        return discarded
