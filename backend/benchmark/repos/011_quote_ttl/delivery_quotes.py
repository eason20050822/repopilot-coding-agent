from collections.abc import Awaitable, Callable

from quote_cache import QuoteCache


class QuoteService:
    def __init__(self, fetch: Callable[[str], Awaitable[int]], lifetime: int):
        self.cache = QuoteCache(lifetime)
        self.fetch = fetch

    async def quote(self, route: str, now: int) -> int:
        cached = self.cache.lookup(route, now)
        if cached is not None:
            return cached

        price = await self.fetch(route)
        self.cache.put(route, price, now)
        return price
