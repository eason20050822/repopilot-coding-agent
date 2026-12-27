import asyncio

import pytest
from profile_book import ProfileBook
from profile_table import ProfileTable


def test_rename_using_padded_handle():
    book = ProfileBook(ProfileTable({"reader": "Lee"}))

    async def check():
        assert await book.display("reader") == "Lee"
        await book.rename(" reader ", " Alex ")
        assert await book.display("reader") == "Alex"

    asyncio.run(check())


def test_unicode_equivalent_handles():
    book = ProfileBook(ProfileTable({"straße": "Route 5"}))

    async def check():
        await book.display("STRASSE")
        await book.rename("Straße", "Route 8")
        assert await book.display("strasse") == "Route 8"

    asyncio.run(check())


def test_update_only_affects_changed_entry():
    table = ProfileTable({"a": "First", "b": "Second"})
    book = ProfileBook(table)

    async def check():
        await book.display("a")
        await book.display("b")
        await book.rename("a", "Next")
        assert await book.display("b") == "Second"
        assert table.reads == 2
        assert await book.display("a") == "Next"

    asyncio.run(check())


def test_invalid_update_leaves_existing_cache():
    table = ProfileTable({"beta": "Known"})
    book = ProfileBook(table)

    async def check():
        await book.display("BETA")
        with pytest.raises(ValueError):
            await book.rename("beta", " ")
        assert await book.display("beta") == "Known"

    asyncio.run(check())
    assert table.reads == 1


def test_cold_rename_does_not_require_a_cached_entry():
    book = ProfileBook(ProfileTable({"c": "Before"}))

    async def check():
        await book.rename("C", "After")
        assert await book.display("c") == "After"

    asyncio.run(check())
