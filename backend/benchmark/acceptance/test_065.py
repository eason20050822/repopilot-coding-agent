import asyncio

import pytest
from previews import Cut, PreviewDesk


def test_departing_follower_does_not_abort_original_or_force_late_restart():
    async def scenario():
        ready = asyncio.Event()
        release = asyncio.Event()
        calls = []
        cut = Cut("bells", 0, 200)

        async def render(item, codec):
            calls.append(item)
            ready.set()
            await release.wait()
            return b"bells"

        desk = PreviewDesk(render)
        first = asyncio.create_task(desk.preview(cut))
        await ready.wait()

        async def join(signal):
            signal.set()
            return await desk.preview(cut)

        second_in = asyncio.Event()
        second = asyncio.create_task(join(second_in))
        await second_in.wait()
        second.cancel()
        with pytest.raises(asyncio.CancelledError):
            await second
        third_in = asyncio.Event()
        third = asyncio.create_task(join(third_in))
        await third_in.wait()
        release.set()
        assert await asyncio.gather(first, third, return_exceptions=True) == [b"bells", b"bells"]
        assert calls == [cut]

    asyncio.run(scenario())
