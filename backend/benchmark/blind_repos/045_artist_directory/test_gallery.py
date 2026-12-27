import asyncio

import pytest

from gallery import Card, Gallery


def test_closing_detail_pane():
    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()
        joined = asyncio.Event()
        calls = []

        async def download(name):
            calls.append(name)
            started.set()
            await release.wait()
            return b"photo"

        gallery = Gallery(download)

        async def detail():
            joined.set()
            return await gallery.card(" MAY ")

        grid = asyncio.create_task(gallery.card("May"))
        await started.wait()
        pane = asyncio.create_task(detail())
        await joined.wait()
        pane.cancel()
        with pytest.raises(asyncio.CancelledError):
            await pane
        release.set()
        assert await grid == Card("May", b"photo")
        assert (await gallery.card("may")).portrait == b"photo"
        assert calls == ["may"]

    asyncio.run(scenario())


def test_concurrent_aliases():
    async def scenario():
        calls = []

        async def download(name):
            calls.append(name)
            return b"ink"

        gallery = Gallery(download)
        cards = await asyncio.gather(gallery.card("Ada   Lee"), gallery.card("ada lee"))
        assert cards == [Card("Ada Lee", b"ink"), Card("ada lee", b"ink")]
        assert calls == ["ada lee"]

    asyncio.run(scenario())


def test_independent_artists():
    async def scenario():
        async def download(name):
            return name.encode()

        gallery = Gallery(download)
        assert (await gallery.card("Jo")).portrait == b"jo"
        assert (await gallery.card("Li")).portrait == b"li"

    asyncio.run(scenario())


def test_empty_result_is_cached():
    async def scenario():
        calls = []

        async def download(name):
            calls.append(name)
            return b""

        gallery = Gallery(download)
        await gallery.card("Q")
        await gallery.card("Q")
        assert calls == ["q"]

    asyncio.run(scenario())


def test_failed_download_can_be_retried():
    async def scenario():
        attempts = []

        async def download(name):
            attempts.append(name)
            if len(attempts) == 1:
                raise LookupError(name)
            return b"ok"

        gallery = Gallery(download)
        with pytest.raises(LookupError):
            await gallery.card("Iris")
        assert (await gallery.card("Iris")).portrait == b"ok"
        assert attempts == ["iris", "iris"]

    asyncio.run(scenario())
