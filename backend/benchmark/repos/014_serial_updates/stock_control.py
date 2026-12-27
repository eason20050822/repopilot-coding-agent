from collections.abc import Awaitable, Callable

from sku_locks import LockPool


class Inventory:
    def __init__(self, initial: dict[str, int]):
        self.locks = LockPool()
        self.counts = dict(initial)

    def count(self, sku: str) -> int:
        return self.counts.get(sku, 0)

    async def adjust(
        self,
        sku: str,
        delta: int,
        persist: Callable[[str, int], Awaitable[None]],
    ) -> int:
        async with self.locks.acquire_for(sku):
            updated = self.count(sku) + delta
            if updated < 0:
                raise ValueError("Insufficient stock")
            await persist(sku, updated)
            self.counts[sku] = updated
            return updated
