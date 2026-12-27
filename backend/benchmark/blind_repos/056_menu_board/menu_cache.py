import asyncio

MenuKey = tuple[str, str]
Menu = tuple[str, ...]


class MenuCache:
    def __init__(self, source):
        self._source = source
        self._values: dict[MenuKey, Menu] = {}
        self._pending: dict[MenuKey, asyncio.Task[Menu]] = {}

    async def get(self, key: MenuKey) -> Menu:
        if key in self._values:
            return self._values[key]
        if key not in self._pending:
            self._pending[key] = asyncio.create_task(self._download(key))
        return await asyncio.shield(self._pending[key])

    async def _download(self, key: MenuKey) -> Menu:
        try:
            menu = tuple(await self._source(*key))
            self._values[key] = menu
            return menu
        finally:
            self._pending.pop(key, None)

    def invalidate(self, branch: str) -> None:
        for table in (self._values, self._pending):
            for key in list(table):
                if key[0] == branch:
                    del table[key]
