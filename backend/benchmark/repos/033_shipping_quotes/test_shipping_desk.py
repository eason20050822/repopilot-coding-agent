import asyncio

import pytest

from carrier_pool import OutsideServiceArea
from shipping_desk import ShippingDesk, ShippingOption


def tariff(cents, *, deferred=False):
    async def quote(postcode, grams):
        if deferred:
            ready = asyncio.Event()
            asyncio.get_running_loop().call_soon(ready.set)
            await ready.wait()
        if cents is None:
            raise OutsideServiceArea(postcode)
        return cents

    return quote


def test_weight_and_normalized_destination_reach_the_carrier():
    async def by_weight(postcode, grams):
        assert postcode == "A3B2"
        return grams // 10

    desk = ShippingDesk({"local": by_weight}, handling_cents=35)
    assert asyncio.run(desk.options("a3 b2", 600)) == [ShippingOption("local", 95)]


def test_free_shipping_is_available():
    desk = ShippingDesk({"pickup": tariff(0)})
    assert asyncio.run(desk.options("12345", 50)) == [ShippingOption("pickup", 0)]


def test_no_coverage():
    desk = ShippingDesk({"local": tariff(None)})
    assert asyncio.run(desk.options("12345", 200)) == []


def test_invalid_parcel():
    with pytest.raises(ValueError):
        asyncio.run(ShippingDesk({}).options("12345", 0))


def test_prices_stay_with_carriers_when_responses_arrive_in_reverse():
    desk = ShippingDesk({"ground": tariff(500, deferred=True), "air": tariff(950)})
    assert asyncio.run(desk.options("90210", 600)) == [
        ShippingOption("ground", 500),
        ShippingOption("air", 950),
    ]


def test_first_decline_only_removes_the_carrier_that_declined():
    desk = ShippingDesk({"rail": tariff(220, deferred=True), "bike": tariff(None)})
    assert asyncio.run(desk.options("12345", 350)) == [ShippingOption("rail", 220)]


def test_providers_overlap():
    calls = []

    async def ground(postcode, grams):
        calls.append("start")
        price = await tariff(500, deferred=True)(postcode, grams)
        calls.append("finish")
        return price

    async def air(postcode, grams):
        calls.append("air")
        return 900

    asyncio.run(ShippingDesk({"ground": ground, "air": air}).options("12345", 350))
    assert calls.index("air") < calls.index("finish")
