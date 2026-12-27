from collections.abc import Callable

Listener = Callable[[str], None]


class OrderEvents:
    def __init__(self):
        self._listeners: list[Listener] = []

    def subscribe(self, listener: Listener) -> None:
        if listener not in self._listeners:
            self._listeners.append(listener)

    def unsubscribe(self, listener: Listener) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    def notify(self, order_id: str) -> None:
        for listener in self._listeners:
            listener(order_id)
