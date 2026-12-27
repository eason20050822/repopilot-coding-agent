import asyncio

import pytest
from outbox import Outbox


def test_cancel_midway_and_resume_with_repeated_values():
    async def scenario():
        calls = []
        entered = asyncio.Event()
        resume = asyncio.Event()

        async def upload(rows):
            calls.append([row["count"] for row in rows])
            if len(calls) == 2:
                entered.set()
                await resume.wait()

        outbox = Outbox(upload, size=1)
        for count in (1, 4, 0):
            outbox.add("W", count)
        active = asyncio.create_task(outbox.flush())
        await entered.wait()
        outbox.add("W", 4)
        outbox.add("W", 9)
        active.cancel()
        with pytest.raises(asyncio.CancelledError):
            await active
        assert await outbox.flush() == 4
        assert calls == [[1], [4], [4], [0], [4], [9]]
        assert outbox.pending() == []

    asyncio.run(scenario())
