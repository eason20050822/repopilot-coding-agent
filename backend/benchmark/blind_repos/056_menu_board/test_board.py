import asyncio

import pytest

from board import MenuBoard


def test_published_during_download():
    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()
        calls = []

        async def kitchen(branch, language):
            calls.append((branch, language))
            if len(calls) == 1:
                started.set()
                await release.wait()
                return ["soup"]
            return ["salad"]

        board = MenuBoard(kitchen)
        early = asyncio.create_task(board.browse("pier"))
        await started.wait()
        board.published("PIER")
        release.set()
        assert await early == ("soup",)
        assert await board.browse("pier") == ("salad",)
        assert len(calls) == 2

    asyncio.run(scenario())


def test_previous_menu_arrives_after_new_menu():
    async def scenario():
        started, release = asyncio.Event(), asyncio.Event()
        revisions = iter(["winter", "spring"])

        async def kitchen(branch, language):
            season = next(revisions)
            if season == "winter":
                started.set()
                await release.wait()
            return [season]

        board = MenuBoard(kitchen)
        early = asyncio.create_task(board.browse("park", "fr"))
        await started.wait()
        board.published("park")
        assert await board.browse("park", "fr") == ("spring",)
        release.set()
        assert await early == ("winter",)
        assert await board.browse("park", "fr") == ("spring",)

    asyncio.run(scenario())


def test_refresh_branch_across_languages():
    async def scenario():
        calls = []

        async def kitchen(branch, language):
            calls.append((branch, language))
            return [branch, language]

        board = MenuBoard(kitchen)
        for branch in ["A", "B"]:
            for lang in ["en", "es"]:
                await board.browse(branch, lang)
        board.published(" a ")
        for branch in ["A", "B"]:
            for lang in ["en", "es"]:
                assert await board.browse(branch, lang) == (branch, lang)
        assert calls == [("A", "en"), ("A", "es"), ("B", "en"), ("B", "es"),
                         ("A", "en"), ("A", "es")]

    asyncio.run(scenario())


def test_simultaneous_requests_use_one_kitchen_order():
    async def scenario():
        calls = []

        async def kitchen(*key):
            calls.append(key)
            return ["tea"]

        board = MenuBoard(kitchen)
        orders = await asyncio.gather(board.browse(" bay "), board.browse("BAY", "EN"))
        assert orders == [("tea",), ("tea",)]
        assert calls == [("BAY", "en")]

    asyncio.run(scenario())


def test_unavailable_menu_can_be_retried():
    async def scenario():
        results = iter([None, ["lemonade"]])

        async def kitchen(*key):
            items = next(results)
            if items is None:
                raise ConnectionError("unavailable")
            return items

        board = MenuBoard(kitchen)
        with pytest.raises(ConnectionError):
            await board.browse("main")
        assert await board.browse("main") == ("lemonade",)

    asyncio.run(scenario())


def test_empty_menu_is_cached():
    async def scenario():
        calls = []

        async def kitchen(*key):
            calls.append(key)
            return []

        board = MenuBoard(kitchen)
        assert await board.browse("hill") == ()
        assert await board.browse("hill") == ()
        assert len(calls) == 1

    asyncio.run(scenario())


def test_language_is_required():
    with pytest.raises(ValueError):
        asyncio.run(MenuBoard(None).browse("G", " "))
