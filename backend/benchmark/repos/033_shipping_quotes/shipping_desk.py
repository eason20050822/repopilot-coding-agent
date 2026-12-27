from dataclasses import dataclass

from carrier_pool import Tariff, query_carriers


@dataclass(frozen=True)
class ShippingOption:
    carrier: str
    price_cents: int


class ShippingDesk:
    def __init__(self, carriers: dict[str, Tariff], handling_cents: int = 0):
        if handling_cents < 0:
            raise ValueError("Handling fee must be nonnegative")
        self._carriers = dict(carriers)
        self._fee = handling_cents

    async def options(self, postcode: str, grams: int) -> list[ShippingOption]:
        postcode = postcode.replace(" ", "").upper()
        if grams <= 0 or not postcode:
            raise ValueError("Invalid parcel or destination")
        offers = await query_carriers(self._carriers, postcode, grams)
        return [ShippingOption(name, cost + self._fee) for name, cost in offers]
