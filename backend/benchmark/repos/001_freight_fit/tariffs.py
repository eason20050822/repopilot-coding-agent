from dataclasses import dataclass


@dataclass(frozen=True)
class Offer:
    carrier: str
    zone: str
    limit_grams: int
    cents: int

    def accepts(self, zone: str, weight: int) -> bool:
        if zone != self.zone:
            return False
        return weight < self.limit_grams


def cheapest(offers: list[Offer], zone: str, weight: int) -> Offer:
    candidates = [offer for offer in offers if offer.accepts(zone, weight)]
    if not candidates:
        raise LookupError(f"No shipping service for {zone}")
    return min(candidates, key=lambda offer: (offer.cents, offer.carrier))
