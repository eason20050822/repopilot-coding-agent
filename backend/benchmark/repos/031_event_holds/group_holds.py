from collections.abc import Iterable

from venue_inventory import SeatInventory


def group_lines(lines: Iterable[tuple[str, int]]) -> dict[str, int]:
    totals: dict[str, int] = {}
    for section, count in lines:
        if count <= 0:
            raise ValueError("invalid booking quantity")
        totals[section] = totals.get(section, 0) + count
    if not totals:
        raise ValueError("empty booking")
    return totals


class HoldDesk:
    def __init__(self, inventory: SeatInventory):
        self._inventory = inventory
        self._holds: dict[str, dict[str, int]] = {}

    def held(self, group: str) -> dict[str, int]:
        return dict(self._holds.get(group, {}))

    def reserve(self, group: str, lines: Iterable[tuple[str, int]]) -> None:
        requested = group_lines(lines)
        previous = self.held(group)
        for section, count in previous.items():
            self._inventory.release(section, count)
        for section, count in requested.items():
            self._inventory.take(section, count)
        self._holds[group] = requested

    def cancel(self, group: str) -> bool:
        previous = self._holds.pop(group, None)
        if previous is None:
            return False
        for section, count in previous.items():
            self._inventory.release(section, count)
        return True
