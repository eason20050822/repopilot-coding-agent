import asyncio

import pytest

from board import DepartureBoard
from timetable import Departure


class Dispatch:
    def __init__(self):
        self.calls = []
        self.ready = asyncio.Event()
        self.release = asyncio.Event()
        self.minute = 60

    async def fetch(self, station, line):
        self.calls.append((station, line))
        snapshot = [(self.minute, "Dock")]
        if len(self.calls) == 1:
            self.ready.set()
            await self.release.wait()
        return snapshot


def test_clear_during_first_lookup():
    async def scenario():
        feed = Dispatch()
        board = DepartureBoard(feed.fetch)
        old = asyncio.create_task(board.departures("East", "A"))
        await feed.ready.wait()
        feed.minute = 72
        board.clear_station(" EAST ")
        feed.release.set()
        assert await old == (Departure(60, "Dock"),)
        assert await board.departures("east", "a") == (Departure(72, "Dock"),)
        assert len(feed.calls) == 2

    asyncio.run(scenario())


def test_old_response_finishes_after_new_response():
    async def scenario():
        feed = Dispatch()
        board = DepartureBoard(feed.fetch)
        old = asyncio.create_task(board.departures("East", "B"))
        await feed.ready.wait()
        feed.minute = 66
        board.clear_station("East")
        fresh = await board.departures("east", "B")
        assert fresh == (Departure(66, "Dock"),)
        feed.release.set()
        await old
        assert await board.departures("East", "B") == fresh
        assert len(feed.calls) == 2

    asyncio.run(scenario())


def test_clearing_all_lines_at_one_station_keeps_other_stations():
    async def scenario():
        feed = Dispatch()
        feed.release.set()
        board = DepartureBoard(feed.fetch)
        for station, line in [("A", "1"), ("A", "2"), ("B", "1")]:
            await board.departures(station, line)
        board.clear_station("a")
        feed.minute = 65
        for line in ("1", "2"):
            assert (await board.departures("A", line))[0].minute == 65
        assert (await board.departures("B", "1"))[0].minute == 60
        assert len(feed.calls) == 5

    asyncio.run(scenario())


def test_empty_departures_are_cached():
    async def scenario():
        calls = []

        async def empty(stop, line):
            calls.append((stop, line))
            return []

        board = DepartureBoard(empty)
        assert await board.departures(" West ", "B") == ()
        assert await board.departures("west", "b") == ()
        assert calls == [("WEST", "B")]

    asyncio.run(scenario())


def test_rows_sorted_and_trimmed():
    async def fetch(station, line):
        return [("36", "Park"), ("8", " Pier ")]

    result = asyncio.run(DepartureBoard(fetch).departures("HQ", "24"))
    assert result == (Departure(8, "Pier"), Departure(36, "Park"))


def test_reject_blank_station():
    with pytest.raises(ValueError):
        asyncio.run(DepartureBoard(None).departures(" ", "24"))
