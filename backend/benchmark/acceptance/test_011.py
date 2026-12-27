import asyncio

from delivery_quotes import QuoteService


def test_staggered_routes_refresh_on_their_own_repeated_deadlines():
    calls = []

    async def fetch(route):
        calls.append(route)
        return len(calls) * 10

    async def check():
        service = QuoteService(fetch, lifetime=3)
        assert await service.quote("east", 5) == 10
        assert await service.quote("west", 6) == 20
        assert await service.quote("east", 8) == 30
        assert await service.quote("west", 8) == 20
        assert await service.quote("west", 9) == 40
        assert await service.quote("east", 11) == 50

    asyncio.run(check())
    assert calls == ["east", "west", "east", "west", "east"]
