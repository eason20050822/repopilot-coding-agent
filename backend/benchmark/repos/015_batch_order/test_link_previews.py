import asyncio

from link_previews import Card, PreviewService


def test_fast_second_link_keeps_its_title():
    async def check():
        arrived = asyncio.Event()

        async def fetch(url):
            if url == "/first":
                await arrived.wait()
                return "First"
            arrived.set()
            return "Second"

        service = PreviewService(fetch)
        return await asyncio.wait_for(service.cards(["/first", "/second"]), timeout=2)

    assert asyncio.run(check()) == [Card("/first", "First"), Card("/second", "Second")]


def test_slow_offline_result_stays_with_its_link():
    async def check():
        online = asyncio.Event()

        async def fetch(url):
            if url == "/missing":
                await online.wait()
                raise OSError("unavailable")
            online.set()
            return "Online"

        service = PreviewService(fetch)
        return await asyncio.wait_for(service.cards(["/missing", "/ok"]), timeout=2)

    assert asyncio.run(check()) == [Card("/missing", "(offline)"), Card("/ok", "Online")]


def test_blank_links_are_removed():
    async def fetch(url):
        return f" {url.upper()} "

    cards = asyncio.run(PreviewService(fetch).cards(["", "  /info ", "  "]))
    assert cards == [Card("/info", "/INFO")]


def test_duplicate_links_count_as_separate_requests():
    calls = []

    async def fetch(url):
        calls.append(url)
        return "FAQ"

    result = asyncio.run(PreviewService(fetch).cards(["/faq", "/faq"]))
    assert result == [Card("/faq", "FAQ"), Card("/faq", "FAQ")]
    assert calls == ["/faq", "/faq"]


def test_empty_title_fallback():
    async def fetch(url):
        return " "

    assert asyncio.run(PreviewService(fetch).cards(["/x"])) == [Card("/x", "(untitled)")]
