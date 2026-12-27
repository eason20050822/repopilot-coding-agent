from collections.abc import Awaitable, Callable

from catalog_keys import Selection


class Catalog:
    def __init__(self, load: Callable[[Selection], Awaitable[str]]):
        self.load = load
        self.pages: dict[tuple[str, ...], str] = {}

    async def page(self, shop: str, department: str, locale: str) -> str:
        selection = Selection.parse(shop, department, locale)
        key = selection.cache_key()
        if key not in self.pages:
            self.pages[key] = await self.load(selection)
        return self.pages[key]

    def clear(self) -> None:
        self.pages.clear()
