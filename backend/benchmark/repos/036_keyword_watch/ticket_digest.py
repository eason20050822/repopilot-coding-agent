from collections.abc import Iterable
from dataclasses import dataclass

from keyword_watch import KeywordWatch


@dataclass(frozen=True)
class Ticket:
    number: int
    subject: str
    body: str = ""
    closed: bool = False


def pending_alerts(tickets: Iterable[Ticket], phrases: Iterable[str]) -> dict[int, list[str]]:
    watch = KeywordWatch(phrases)
    alerts = {}
    for ticket in tickets:
        if ticket.closed:
            continue
        matches = watch.mentions(f"{ticket.subject}\n{ticket.body}")
        if matches:
            alerts[ticket.number] = matches
    return alerts
