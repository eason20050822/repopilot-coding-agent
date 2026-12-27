from collections.abc import Iterable, Iterator

from layout import Row


def blocks(row: Row, size: int) -> Iterator[tuple[int, ...]]:
    open_seats = row.available()
    for start in range(len(open_seats) - size + 1):
        group = tuple(open_seats[start:start + size])
        if row.aisles_after.isdisjoint(group):
            yield group


def recommend(rows: Iterable[Row], size: int) -> tuple[str, tuple[int, ...]] | None:
    if size < 1:
        raise ValueError("empty party")
    for row in rows:
        best = min(
            blocks(row, size),
            key=lambda group: (abs(group[0] + group[-1] - row.width - 1), group[0]),
            default=None,
        )
        if best:
            return row.name, best
    return None
