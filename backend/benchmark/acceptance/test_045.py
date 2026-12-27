import asyncio

import pytest
from gallery import Card, Gallery


def test_first_request_cancelled_while_second_and_third_share_download():
    async def scenario():
        started = asyncio.Event()
        second = asyncio.Event()
        release = asyncio.Event()
        calls = []

        async def download(name):
            calls.append(name)
            started.set()
            await release.wait()
            return b"portrait"

        gallery = Gallery(download)

        async def another():
            second.set()
            return await gallery.card("Lux")

        first = asyncio.create_task(gallery.card("lux"))
        await started.wait()
        other = asyncio.create_task(another())
        await second.wait()
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        late = asyncio.create_task(gallery.card("LUX"))
        release.set()
        assert await other == Card("Lux", b"portrait")
        assert await late == Card("LUX", b"portrait")
        assert (await gallery.card("lux")).portrait == b"portrait"
        assert calls == ["lux"]

    asyncio.run(scenario())
