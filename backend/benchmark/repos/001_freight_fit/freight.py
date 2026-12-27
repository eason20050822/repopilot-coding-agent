from dataclasses import dataclass

from tariffs import Offer, cheapest


@dataclass(frozen=True)
class Parcel:
    contents: int
    packaging: int = 0

    def gross_grams(self) -> int:
        if self.contents <= 0 or self.packaging < 0:
            raise ValueError("Invalid parcel weight")
        return self.contents + self.packaging


def book_freight(zone: str, parcels: list[Parcel], offers: list[Offer]) -> str:
    if not parcels:
        raise ValueError("Missing shipment")
    gross = sum(p.gross_grams() for p in parcels)
    selected = cheapest(offers, zone, gross)
    return selected.carrier
