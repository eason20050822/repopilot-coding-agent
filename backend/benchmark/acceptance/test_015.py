import asyncio

from link_previews import Card, PreviewService


def test_fast_middle_link_between_duplicate_untitled_pages():
    async def check():
        draft_started = asyncio.Event()
        index_ready = asyncio.Event()
        calls = []

        async def fetch(url):
            calls.append(url)
            if url == "/draft":
                draft_started.set()
                await index_ready.wait()
                return " "
            await draft_started.wait()
            index_ready.set()
            return " Index "

        links = [" /draft ", "", "/index", "/draft"]
        cards = await PreviewService(fetch).cards(links)
        assert cards == [
            Card("/draft", "(untitled)"),
            Card("/index", "Index"),
            Card("/draft", "(untitled)"),
        ]
        assert calls.count("/draft") == 2

    asyncio.run(asyncio.wait_for(check(), timeout=2))
