import asyncio

import pytest
from stock_control import Inventory


async def save(sku, count):
    return None


def test_same_sku_preserves_both_writes():
    stock = Inventory({})

    async def check():
        first_entered = asyncio.Event()
        second_requested = asyncio.Event()
        release = asyncio.Event()

        async def hold(sku, count):
            first_entered.set()
            await release.wait()

        async def second():
            second_requested.set()
            return await stock.adjust("pencil", 5, save)

        first_task = asyncio.create_task(stock.adjust("pencil", 3, hold))
        await first_entered.wait()
        second_task = asyncio.create_task(second())
        await second_requested.wait()
        release.set()
        return await asyncio.gather(first_task, second_task)

    totals = asyncio.run(asyncio.wait_for(check(), timeout=2))
    assert stock.count("pencil") == 8
    assert totals == [3, 8]


def test_another_sku_can_finish_while_first_is_saving():
    stock = Inventory({"red": 2, "blue": 4})

    async def check():
        async def persist_red(sku, count):
            await asyncio.wait_for(stock.adjust("blue", -1, save), timeout=2)

        await stock.adjust("red", 2, persist_red)

    asyncio.run(check())
    assert stock.counts == {"red": 4, "blue": 3}


def test_failed_save_releases_sku_for_retry():
    stock = Inventory({"hat": 4})

    async def check():
        async def reject(sku, count):
            raise OSError("Busy")

        with pytest.raises(OSError):
            await stock.adjust("hat", -1, reject)
        assert stock.count("hat") == 4
        return await asyncio.wait_for(stock.adjust("hat", 1, save), timeout=2)

    assert asyncio.run(check()) == 5


def test_underflow_rejected():
    stock = Inventory({"cap": 2})
    with pytest.raises(ValueError):
        asyncio.run(stock.adjust("cap", -3, save))
    assert stock.count("cap") == 2


def test_empty_sku_rejected():
    stock = Inventory({})
    with pytest.raises(ValueError):
        asyncio.run(stock.adjust("", 1, save))
    assert stock.counts == {}
