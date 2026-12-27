from collections.abc import Iterator
from dataclasses import dataclass

from page_window import Window


@dataclass(frozen=True)
class PageJob:
    table: str
    offset: int
    length: int


def backfill_plan(table: str, cursor: int, rows: int, size: int) -> Iterator[PageJob]:
    if not table.strip():
        raise ValueError("Missing table name")
    window = Window(cursor, rows, size)
    for index in range(window.page_count()):
        start, stop = window.bounds(index)
        yield PageJob(table, start, stop - start)
