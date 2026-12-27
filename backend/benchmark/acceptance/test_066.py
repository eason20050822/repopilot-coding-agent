import asyncio

from board import DepartureBoard
from timetable import Departure


def test_pending_lookups_for_two_stations_and_repeated_clear():
    async def scenario():
        started = [asyncio.Event(), asyncio.Event(), asyncio.Event()]
        release = [asyncio.Event(), asyncio.Event(), asyncio.Event()]
        calls = []

        async def fetch(station, line):
            index = len(calls)
            calls.append((station, line))
            if index < len(started):
                started[index].set()
                await release[index].wait()
            return [(100 + index, "Harbor")]

        board = DepartureBoard(fetch)
        first = asyncio.create_task(board.departures("AA", "1"))
        await started[0].wait()
        neighbor = asyncio.create_task(board.departures("BB", "1"))
        await started[1].wait()
        board.clear_station("aa")
        second = asyncio.create_task(board.departures("AA", "1"))
        await started[2].wait()
        board.clear_station("AA")
        assert await board.departures("AA", "1") == (Departure(103, "Harbor"),)
        for index, task in [(2, second), (1, neighbor), (0, first)]:
            release[index].set()
            assert await task == (Departure(100 + index, "Harbor"),)
        assert await board.departures("AA", "1") == (Departure(103, "Harbor"),)
        assert await board.departures("BB", "1") == (Departure(101, "Harbor"),)
        assert len(calls) == 4

    asyncio.run(scenario())
