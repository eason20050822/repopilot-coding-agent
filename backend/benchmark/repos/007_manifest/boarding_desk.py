from dataclasses import dataclass, field

from flight_manifest import Manifest


@dataclass
class BoardingDesk:
    manifest: Manifest
    boarded: set[str] = field(default_factory=set)

    def board_party(self, booking: str, adults: int, children: int) -> bool:
        if booking in self.boarded:
            return False
        if adults + children == 0:
            raise ValueError("empty party")
        self.manifest.register(children, adults)
        self.boarded.add(booking)
        return True

    def seats_left(self) -> int:
        return self.manifest.capacity - self.manifest.occupied
