import asyncio

from board import MenuBoard


def test_old_response_while_replacement_still_pending():
    async def scenario():
        seen = []
        release = [asyncio.Event(), asyncio.Event()]
        starts = [asyncio.Event(), asyncio.Event()]

        async def kitchen(branch, language):
            index = len(seen)
            seen.append((branch, language))
            if index < 2:
                starts[index].set()
                await release[index].wait()
            return [f"meal-{index}"]

        board = MenuBoard(kitchen)
        old = asyncio.create_task(board.browse("C", "de"))
        await starts[0].wait()
        board.published("c")
        current = asyncio.create_task(board.browse("C", "DE"))
        await starts[1].wait()
        release[0].set()
        assert await old == ("meal-0",)
        joined = asyncio.Event()

        async def customer():
            joined.set()
            return await board.browse("C", "de")

        later = asyncio.create_task(customer())
        await joined.wait()
        release[1].set()
        assert await asyncio.gather(current, later) == [("meal-1",), ("meal-1",)]
        assert seen == [("C", "de"), ("C", "de")]
        assert await board.browse("c", "de") == ("meal-1",)

    asyncio.run(scenario())
