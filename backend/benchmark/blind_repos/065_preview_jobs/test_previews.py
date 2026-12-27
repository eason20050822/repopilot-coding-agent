import asyncio

import pytest

from previews import Cut, PreviewDesk


SAMPLE = Cut("wind", 10, 510)


class Mixer:
    def __init__(self):
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = []

    async def render(self, cut, codec):
        self.calls.append((cut, codec))
        self.started.set()
        await self.release.wait()
        return f"{cut.track}:{codec}".encode()


def test_closing_first_editor_keeps_second_editor_playing():
    async def scenario():
        mixer = Mixer()
        desk = PreviewDesk(mixer.render)
        first = asyncio.create_task(desk.preview(SAMPLE))
        await mixer.started.wait()
        joined = asyncio.Event()

        async def listen():
            joined.set()
            return await desk.preview(SAMPLE)

        second = asyncio.create_task(listen())
        await joined.wait()
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        mixer.release.set()
        result = await asyncio.gather(second, return_exceptions=True)
        assert result == [b"wind:aac"]
        assert mixer.calls == [(SAMPLE, "aac")]

    asyncio.run(scenario())


def test_equivalent_previews_share_one_render():
    async def scenario():
        mixer = Mixer()
        desk = PreviewDesk(mixer.render)
        both = asyncio.gather(desk.preview(SAMPLE, " AAC "), desk.preview(Cut("wind", 10, 510)))
        await mixer.started.wait()
        mixer.release.set()
        assert await both == [b"wind:aac", b"wind:aac"]
        assert mixer.calls == [(SAMPLE, "aac")]

    asyncio.run(scenario())


def test_separate_codecs_render_independently():
    async def scenario():
        mixer = Mixer()
        desk = PreviewDesk(mixer.render)
        mixer.release.set()
        results = await asyncio.gather(desk.preview(SAMPLE), desk.preview(SAMPLE, "OPUS"))
        assert results == [b"wind:aac", b"wind:opus"]
        assert len(mixer.calls) == 2

    asyncio.run(scenario())


def test_completed_render_is_not_kept():
    async def scenario():
        mixer = Mixer()
        mixer.release.set()
        desk = PreviewDesk(mixer.render)
        await desk.preview(SAMPLE)
        await desk.preview(SAMPLE)
        assert len(mixer.calls) == 2

    asyncio.run(scenario())


def test_retry_after_failure():
    async def scenario():
        attempts = []

        async def render(cut, codec):
            attempts.append(codec)
            if len(attempts) == 1:
                raise RuntimeError("render failed")
            return b"ok"

        desk = PreviewDesk(render)
        with pytest.raises(RuntimeError):
            await desk.preview(SAMPLE)
        assert await desk.preview(SAMPLE) == b"ok"

    asyncio.run(scenario())


def test_reject_invalid_range():
    with pytest.raises(ValueError):
        Cut("wind", 10, 10)
