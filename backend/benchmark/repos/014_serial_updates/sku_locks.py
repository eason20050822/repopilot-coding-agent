import asyncio


class LockPool:
    def __init__(self):
        self.entries: dict[str, asyncio.Lock] = {}

    def acquire_for(self, key: str) -> asyncio.Lock:
        if not key:
            raise ValueError("A nonempty key is required")
        return self.entries.get(key, asyncio.Lock())

    def busy(self, key: str) -> bool:
        lock = self.entries.get(key)
        return lock is not None and lock.locked()
