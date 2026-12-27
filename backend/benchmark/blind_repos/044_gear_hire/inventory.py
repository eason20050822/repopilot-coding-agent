class Shortage(ValueError):
    pass


class Inventory:
    def __init__(self, counts):
        self._free = dict(counts)

    def available(self, item):
        return self._free.get(item, 0)

    def take(self, items):
        if not items or any(type(qty) is not int or qty < 1 for qty in items.values()):
            raise ValueError("specify positive whole quantities")
        for item, qty in items.items():
            if self.available(item) < qty:
                raise Shortage(item)
        for item, qty in items.items():
            self._free[item] -= qty

    def give_back(self, items):
        for item, qty in items.items():
            self._free[item] += qty
