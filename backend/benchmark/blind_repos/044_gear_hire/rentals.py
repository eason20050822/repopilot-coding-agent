from inventory import Inventory


class HireDesk:
    def __init__(self, inventory: Inventory):
        self.inventory = inventory
        self._bookings = {}

    def reserve(self, ref, items):
        if ref in self._bookings:
            raise ValueError("duplicate booking")
        request = dict(items)
        self.inventory.take(request)
        self._bookings[ref] = request

    def booking(self, ref):
        return self._bookings[ref].copy()

    def cancel(self, ref):
        self.inventory.give_back(self._bookings.pop(ref))

    def revise(self, ref, items):
        self.cancel(ref)
        self.reserve(ref, items)
