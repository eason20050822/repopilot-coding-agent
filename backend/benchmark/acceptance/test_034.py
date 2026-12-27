import asyncio

import pytest
from upload_guard import UploadGuard


def test_three_generations_with_a_cancelled_waiter_and_a_late_error():
    async def check():
        fetched = asyncio.Queue()

        async def fetch(team):
            result = asyncio.get_running_loop().create_future()
            fetched.put_nowait((team, result))
            return await result

        guard = UploadGuard(fetch)
        calls, replies = [], []
        for _ in range(3):
            guard.policy_changed(" S ")
            calls.append(asyncio.create_task(guard.allows("s", 5)))
            name, result = await fetched.get()
            assert name == "s"
            replies.append(result)

        other = asyncio.create_task(guard.allows(" S", 4))
        await asyncio.sleep(0)
        other.cancel()
        with pytest.raises(asyncio.CancelledError):
            await other
        replies[1].set_exception(ValueError("old"))
        with pytest.raises(ValueError, match="old"):
            await calls[1]
        replies[2].set_result(3)
        assert not await calls[2]
        replies[0].set_result(6)
        assert await calls[0]
        assert not await guard.allows("s  ", 4)
        assert fetched.empty()

    asyncio.run(asyncio.wait_for(check(), timeout=3))
