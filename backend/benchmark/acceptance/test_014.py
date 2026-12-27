import asyncio

from stock_control import Inventory


def test_withdrawal_waits_for_pending_first_restock_before_checking_balance():
    async def check():
        stock = Inventory({})
        saving = asyncio.Event()
        withdrawing = asyncio.Event()
        writes = []

        async def persist(sku, count):
            writes.append(count)
            if count == 7:
                saving.set()
                await withdrawing.wait()

        async def withdraw():
            await saving.wait()
            withdrawing.set()
            return await stock.adjust("ink", -4, persist)

        totals = await asyncio.gather(stock.adjust("ink", 7, persist), withdraw())
        assert totals == [7, 3]
        assert writes == [7, 3]
        assert stock.count("ink") == 3

    asyncio.run(asyncio.wait_for(check(), timeout=2))
