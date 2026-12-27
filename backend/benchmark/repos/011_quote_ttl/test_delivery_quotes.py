import asyncio

import pytest
from delivery_quotes import QuoteService


def prices(lifetime=5):
    requested = []

    async def fetch(route):
        requested.append(route)
        return 100 * (len(requested) - 1)

    return QuoteService(fetch, lifetime), requested


def test_refresh_on_deadline():
    service, requests = prices()

    async def check():
        assert await service.quote("A", 10) == 0
        assert await service.quote("A", 15) == 100
        assert await service.quote("A", 16) == 100

    asyncio.run(check())
    assert requests == ["A", "A"]


def test_zero_lifetime_always_fetches():
    service, requests = prices(lifetime=0)

    async def check():
        await service.quote("A", 4)
        await service.quote("A", 4)

    asyncio.run(check())
    assert requests == ["A", "A"]


def test_free_delivery_reused_until_deadline():
    service, requests = prices()

    async def check():
        assert await service.quote("A", 10) == 0
        assert await service.quote("A", 14) == 0

    asyncio.run(check())
    assert requests == ["A"]


def test_late_fetch_uses_new_lifetime():
    service, requests = prices()

    async def check():
        assert await service.quote("A", 20) == 0
        assert await service.quote("A", 48) == 100
        assert await service.quote("A", 52) == 100

    asyncio.run(check())
    assert requests == ["A", "A"]


def test_different_routes_have_independent_records():
    service, requests = prices()

    async def check():
        assert await service.quote("A", 0) == 0
        assert await service.quote("B", 0) == 100
        assert await service.quote("A", 0) == 0

    asyncio.run(check())
    assert requests == ["A", "B"]


def test_negative_lifetime_rejected():
    with pytest.raises(ValueError):
        prices(-1)
