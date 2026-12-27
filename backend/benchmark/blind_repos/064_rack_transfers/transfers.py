from racks import Rack


class TransferDesk:
    def __init__(self, racks: dict[str, Rack]):
        self.racks = dict(racks)
        self._completed = set()

    def move(self, slip, origin, destination, units):
        """Return True on a new transfer and False on replay."""
        if slip in self._completed:
            return False
        source = self.racks[origin]
        target = self.racks[destination]
        if source is target:
            raise ValueError("choose two different racks")
        self._completed.add(slip)
        source.take(units)
        target.put(units)
        return True
