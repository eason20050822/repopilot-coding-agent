from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import TypeVar, Generic


T = TypeVar("T")


class NoticeBus(Generic[T]):
    def __init__(self):
        self._channels = defaultdict(list)

    def subscribe(self, channel: str, handler: Callable[[T], Awaitable[None]]):
        listeners = self._channels[channel]
        entry = (object(), handler)
        listeners.append(entry)

        def unsubscribe():
            if entry in listeners:
                listeners.remove(entry)

        return unsubscribe

    async def send(self, channel: str, notice: T) -> int:
        delivered = 0
        for _, handler in self._channels.get(channel, ()):
            await handler(notice)
            delivered += 1
        return delivered
