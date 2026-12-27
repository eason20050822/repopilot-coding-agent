import asyncio

from profile_book import ProfileBook
from profile_table import ProfileTable


def test_repeated_alias_renames_preserve_a_similarly_named_cached_profile():
    table = ProfileTable({"jo": "Jane", "joe": "Joseph"})
    book = ProfileBook(table)

    async def check():
        assert await book.display("JOE") == "Joseph"
        assert await book.display(" Jo ") == "Jane"
        for handle, name in [("JO", "Jean"), ("\tJo\n", "Joan")]:
            await book.rename(handle, f" {name} ")
            reads = table.reads
            assert await book.display("joe") == "Joseph"
            assert table.reads == reads
            assert await book.display("jO") == name

    asyncio.run(check())
