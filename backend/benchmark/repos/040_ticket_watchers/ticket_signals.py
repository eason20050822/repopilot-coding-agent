from itertools import count
from typing import Callable, Generic, TypeVar


Event = TypeVar("Event")


class Signal(Generic[Event]):
    def __init__(self):
        self._ids = count()
        self._listeners: dict[int, Callable[[Event], None]] = {}

    def subscribe(self, callback: Callable[[Event], None]) -> Callable[[], None]:
        key = next(self._ids)
        self._listeners[key] = callback

        def cancel():
            self._listeners.pop(key, None)

        return cancel

    def publish(self, event: Event) -> None:
        batch = tuple(self._listeners.values())
        for callback in batch:
            callback(event)
