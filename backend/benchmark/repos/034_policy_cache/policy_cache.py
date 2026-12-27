import asyncio
from collections.abc import Awaitable, Callable


class PolicyCache:
    def __init__(self, fetch: Callable[[str], Awaitable[int]]):
        self._fetch = fetch
        self._limits: dict[str, int] = {}
        self._pending: dict[str, asyncio.Task[int]] = {}

    async def get(self, team: str) -> int:
        if team in self._limits:
            return self._limits[team]
        if team not in self._pending:
            self._pending[team] = asyncio.create_task(self._refresh(team))
        return await asyncio.shield(self._pending[team])

    async def _refresh(self, team: str) -> int:
        try:
            limit = await self._fetch(team)
            self._limits[team] = limit
            return limit
        finally:
            self._pending.pop(team, None)

    def invalidate(self, team: str) -> None:
        self._limits.pop(team, None)
        self._pending.pop(team, None)
