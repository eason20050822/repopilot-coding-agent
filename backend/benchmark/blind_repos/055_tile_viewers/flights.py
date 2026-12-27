import asyncio
from collections.abc import Callable, Hashable, Coroutine
from typing import Any


class Flights:
    def __init__(self):
        self._active: dict[Hashable, asyncio.Task[bytes]] = {}

    async def run(self, key: Hashable, draw: Callable[[], Coroutine[Any, Any, bytes]]) -> bytes:
        task = self._active.get(key)
        if task is None or task.done():
            task = asyncio.create_task(draw())
            self._active[key] = task
            task.add_done_callback(lambda finished: self._retire(key, finished))
        return await task

    def _retire(self, key: Hashable, task: asyncio.Task[bytes]) -> None:
        if self._active.get(key) is task:
            del self._active[key]
        if not task.cancelled():
            task.exception()
