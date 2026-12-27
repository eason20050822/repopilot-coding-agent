from collections.abc import Mapping


class SoldOut(ValueError):
    pass


class SeatInventory:
    def __init__(self, capacity: Mapping[str, int]):
        if any(size < 0 for size in capacity.values()):
            raise ValueError("negative section size")
        self._capacity = dict(capacity)
        self._free = dict(capacity)

    def remaining(self, section: str) -> int:
        return self._free[section]

    def take(self, section: str, count: int) -> None:
        if count <= 0:
            raise ValueError("expected a positive seat count")
        if count > self.remaining(section):
            raise SoldOut(section)
        self._free[section] -= count

    def release(self, section: str, count: int) -> None:
        updated = self.remaining(section) + count
        if count <= 0 or updated > self._capacity[section]:
            raise ValueError("invalid seat return")
        self._free[section] = updated
