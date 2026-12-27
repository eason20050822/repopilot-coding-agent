import asyncio

import pytest
from tiles import MapTiles


def test_cancelling_a_later_viewer_among_three():
    async def scenario():
        drawing = asyncio.Event()
        gate = asyncio.Event()
        arrivals = [asyncio.Event(), asyncio.Event()]
        draws = []

        async def render(*key):
            draws.append(key)
            drawing.set()
            await gate.wait()
            return b"coast"

        service = MapTiles(render)

        async def join(event):
            event.set()
            return await service.fetch(4, 12, 1, "sea")

        original = asyncio.create_task(service.fetch(4, 12, 1, "sea"))
        await drawing.wait()
        followers = [asyncio.create_task(join(event)) for event in arrivals]
        for event in arrivals:
            await event.wait()
        followers[0].cancel()
        gate.set()
        with pytest.raises(asyncio.CancelledError):
            await followers[0]
        assert await asyncio.gather(original, followers[1]) == [b"coast", b"coast"]
        assert len(draws) == 1

    asyncio.run(scenario())
