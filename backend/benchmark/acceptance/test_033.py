import asyncio

from carrier_pool import OutsideServiceArea
from shipping_desk import ShippingDesk, ShippingOption


def test_middle_carrier_declines_before_free_and_paid_quotes_arrive():
    async def check():
        declined = asyncio.Event()
        pickup_ready = asyncio.Event()

        async def courier(postcode, grams):
            await pickup_ready.wait()
            return 450

        async def rail(postcode, grams):
            declined.set()
            raise OutsideServiceArea(postcode)

        async def pickup(postcode, grams):
            await declined.wait()
            pickup_ready.set()
            return 0

        desk = ShippingDesk({"courier": courier, "rail": rail, "pickup": pickup}, handling_cents=25)
        assert await desk.options("B2", 500) == [
            ShippingOption("courier", 475),
            ShippingOption("pickup", 25),
        ]

    asyncio.run(asyncio.wait_for(check(), timeout=2))
