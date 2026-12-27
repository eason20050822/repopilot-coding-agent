import asyncio

import pytest

from outbox import Outbox


def test_retry_after_partial_upload():
    async def scenario():
        attempts = []
        started = asyncio.Event()
        finish = asyncio.Event()

        async def upload(rows):
            attempts.append([row["site"] for row in rows])
            if len(attempts) == 2:
                started.set()
                await finish.wait()
                raise OSError("offline")

        box = Outbox(upload, size=2)
        for site in "ABCDE":
            box.add(site, 1)
        run = asyncio.create_task(box.flush())
        await started.wait()
        box.add("F", 4)
        finish.set()
        with pytest.raises(OSError):
            await run
        assert [row["site"] for row in box.pending()] == list("CDEF")
        assert await box.flush() == 4
        assert attempts == [["A", "B"], ["C", "D"], ["C", "D"], ["E", "F"]]

    asyncio.run(scenario())


def test_add_during_successful_upload():
    async def scenario():
        async def upload(rows):
            box.add("Lagoon", 5)

        box = Outbox(upload)
        box.add("Stream", 2)
        assert await box.flush() == 1
        assert box.pending() == [{"site": "Lagoon", "count": 5}]

    asyncio.run(scenario())


def test_failed_batch_stays_available():
    async def scenario():
        async def upload(rows):
            raise OSError("offline")

        box = Outbox(upload)
        box.add("Dune", 0)
        with pytest.raises(OSError):
            await box.flush()
        assert box.pending() == [{"site": "Dune", "count": 0}]

    asyncio.run(scenario())


def test_short_last_batch_and_empty_flush():
    async def scenario():
        batches = []

        async def upload(rows):
            batches.append(rows)

        box = Outbox(upload, size=2)
        for count in [1, 1, 0]:
            box.add(" Bay ", count)
        assert await box.flush() == 3
        assert await box.flush() == 0
        assert [len(rows) for rows in batches] == [2, 1]
        assert batches[-1] == [{"site": "Bay", "count": 0}]

    asyncio.run(scenario())


def test_field_validation():
    box = Outbox(None)
    with pytest.raises(ValueError):
        box.add("Forest", -1)
    assert box.pending() == []
