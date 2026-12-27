import asyncio

import pytest

from tiles import MapTiles


def test_closing_first_viewer():
    async def scenario():
        started, joined, finish = asyncio.Event(), asyncio.Event(), asyncio.Event()
        draws = []

        async def render(*key):
            draws.append(key)
            started.set()
            await finish.wait()
            return b"forest"

        tiles = MapTiles(render)

        async def second_view():
            joined.set()
            return await tiles.fetch(3, 2, 0)

        first = asyncio.create_task(tiles.fetch(3, 2, 0))
        await started.wait()
        other = asyncio.create_task(second_view())
        await joined.wait()
        first.cancel()
        finish.set()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert await other == b"forest"
        assert draws == [(3, 2, 0, "road")]

    asyncio.run(scenario())


def test_parallel_views_share_one_draw():
    async def scenario():
        draws = []

        async def render(*key):
            draws.append(key)
            return b"lake"

        tiles = MapTiles(render)
        views = await asyncio.gather(*(tiles.fetch(2, 0, 3) for _ in range(4)))
        assert views == [b"lake"] * 4
        assert len(draws) == 1

    asyncio.run(scenario())


def test_theme_is_part_of_the_tile():
    async def scenario():
        async def render(zoom, x, y, theme):
            return theme.encode()

        tiles = MapTiles(render)
        pair = await asyncio.gather(tiles.fetch(0, 0, 0), tiles.fetch(0, 0, 0, "night"))
        assert pair == [b"road", b"night"]

    asyncio.run(scenario())


def test_later_view_gets_new_art():
    async def scenario():
        frames = iter([b"before", b"after"])

        async def render(*key):
            return next(frames)

        tiles = MapTiles(render)
        assert await tiles.fetch(1, 1, 1) == b"before"
        assert await tiles.fetch(1, 1, 1) == b"after"

    asyncio.run(scenario())


def test_failed_render_can_be_retried():
    async def scenario():
        calls = []

        async def render(*key):
            calls.append(key)
            if len(calls) == 1:
                raise LookupError("source unavailable")
            return b"ok"

        tiles = MapTiles(render)
        with pytest.raises(LookupError):
            await tiles.fetch(4, 1, 2)
        assert await tiles.fetch(4, 1, 2) == b"ok"

    asyncio.run(scenario())


def test_coordinate_must_be_inside_map():
    async def render(*key):
        return b"unexpected"

    with pytest.raises(ValueError):
        asyncio.run(MapTiles(render).fetch(1, 2, 1))
