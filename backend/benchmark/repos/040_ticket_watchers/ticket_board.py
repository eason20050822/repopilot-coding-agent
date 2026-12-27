from dataclasses import dataclass
from typing import Callable

from ticket_signals import Signal


@dataclass(frozen=True)
class StatusChange:
    ticket: str
    before: str
    after: str


class TicketBoard:
    def __init__(self, tickets: dict[str, str]):
        self._states = tickets.copy()
        self._changes = Signal[StatusChange]()

    def watch(self, callback: Callable[[StatusChange], None]) -> Callable[[], None]:
        return self._changes.subscribe(callback)

    def move(self, ticket: str, state: str) -> None:
        previous = self._states[ticket]
        if previous == state:
            return
        self._states[ticket] = state
        self._changes.publish(StatusChange(ticket, previous, state))
