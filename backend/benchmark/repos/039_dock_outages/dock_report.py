from datetime import datetime
from typing import Iterable

from dock_windows import Closure, consolidate


def parse_closure(record: dict[str, str]) -> Closure:
    return Closure(
        dock=record["dock"].strip().upper(),
        start=datetime.fromisoformat(record["start"]),
        end=datetime.fromisoformat(record["end"]),
    )


def build_outage_report(records: Iterable[dict[str, str]]) -> list[dict]:
    closures = (parse_closure(record) for record in records)
    return [
        {
            "dock": window.dock,
            "start": window.start.isoformat(timespec="minutes"),
            "minutes": window.minutes,
        }
        for window in consolidate(closures)
    ]
