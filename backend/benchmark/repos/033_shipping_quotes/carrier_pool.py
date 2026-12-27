import asyncio
from collections.abc import Awaitable, Callable, Mapping


class OutsideServiceArea(Exception):
    pass


Tariff = Callable[[str, int], Awaitable[int]]


async def _request(tariff: Tariff, postcode: str, grams: int) -> int | None:
    try:
        return await tariff(postcode, grams)
    except OutsideServiceArea:
        return None


async def query_carriers(
    carriers: Mapping[str, Tariff], postcode: str, grams: int
) -> list[tuple[str, int]]:
    jobs = [
        asyncio.create_task(_request(tariff, postcode, grams))
        for tariff in carriers.values()
    ]
    offers = []
    for name, response in zip(carriers, asyncio.as_completed(jobs)):
        cents = await response
        if cents is not None:
            offers.append((name, cents))
    return offers
