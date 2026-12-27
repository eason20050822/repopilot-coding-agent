import asyncio

import pytest

from upload_guard import UploadGuard


def test_reuses_team_limits_and_invalidates_only_the_named_team():
    reads = []

    async def fetch(team):
        reads.append(team)
        return 100

    async def scenario():
        guard = UploadGuard(fetch)
        assert await guard.allows(" Media ", 100)
        assert not await guard.allows("media", 101)
        assert await guard.allows("ops", 5)
        guard.policy_changed("MEDIA")
        assert await guard.allows("ops", 60)
        assert await guard.allows("media", 20)

    asyncio.run(asyncio.wait_for(scenario(), timeout=2.0))
    assert reads == ["media", "ops", "media"]


def test_lookup_failure_can_be_retried():
    replies = iter([None, 30])

    async def fetch(team):
        limit = next(replies)
        if limit is None:
            raise ConnectionError("Offline")
        return limit

    async def scenario():
        guard = UploadGuard(fetch)
        with pytest.raises(ConnectionError):
            await guard.allows("media", 10)
        assert await guard.allows("media", 10)

    asyncio.run(asyncio.wait_for(scenario(), timeout=2.0))


class PolicySource:
    def __init__(self):
        self.reads = []
        self.started = asyncio.Event()
        self.reply = asyncio.get_running_loop().create_future()

    async def fetch(self, team):
        self.reads.append(team)
        self.started.set()
        return await self.reply


def test_concurrent_checks_share_one_read():
    async def scenario():
        source = PolicySource()
        guard = UploadGuard(source.fetch)
        checks = asyncio.gather(guard.allows("ops", 40), guard.allows("ops", 70))
        await asyncio.wait_for(source.started.wait(), timeout=1.0)
        source.reply.set_result(50)
        assert await checks == [True, False]
        assert source.reads == ["ops"]

    asyncio.run(asyncio.wait_for(scenario(), timeout=2.0))


def test_invalidated_response_cannot_refill_an_empty_cache():
    async def scenario():
        source = PolicySource()
        guard = UploadGuard(source.fetch)
        original = asyncio.create_task(guard.allows("ops", 70))
        await asyncio.wait_for(source.started.wait(), timeout=1.0)
        guard.policy_changed("ops")
        source.reply.set_result(100)
        assert await original

        source.reply = asyncio.get_running_loop().create_future()
        source.reply.set_result(50)
        assert not await guard.allows("ops", 70)

    asyncio.run(asyncio.wait_for(scenario(), timeout=2.0))


def test_old_success_arriving_last_cannot_undo_a_policy_change():
    async def scenario():
        source = PolicySource()
        guard = UploadGuard(source.fetch)
        original = asyncio.create_task(guard.allows("ops", 70))
        await asyncio.wait_for(source.started.wait(), timeout=1.0)
        old_reply = source.reply
        guard.policy_changed("ops")
        source.reply = asyncio.get_running_loop().create_future()
        source.reply.set_result(50)
        assert not await guard.allows("ops", 70)

        old_reply.set_result(100)
        assert await original
        assert not await guard.allows("ops", 70)
        assert len(source.reads) == 2

    asyncio.run(asyncio.wait_for(scenario(), timeout=2.0))


def test_old_failure_does_not_split_the_replacement_lookup():
    async def scenario():
        source = PolicySource()
        guard = UploadGuard(source.fetch)
        original = asyncio.create_task(guard.allows("ops", 70))
        await asyncio.wait_for(source.started.wait(), timeout=1.0)
        old_reply = source.reply
        guard.policy_changed("ops")
        source.started.clear()
        source.reply = asyncio.get_running_loop().create_future()
        replacement = asyncio.create_task(guard.allows("ops", 70))
        await asyncio.wait_for(source.started.wait(), timeout=1.0)

        old_reply.set_exception(ConnectionError("Previous read failed"))
        with pytest.raises(ConnectionError):
            await original

        follower = asyncio.create_task(guard.allows("ops", 20))
        source.reply.set_result(50)
        assert await asyncio.gather(replacement, follower) == [False, True]
        assert source.reads == ["ops", "ops"]

    asyncio.run(asyncio.wait_for(scenario(), timeout=2.0))
