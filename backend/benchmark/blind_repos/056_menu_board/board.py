from menu_cache import Menu, MenuCache


def branch_code(name: str) -> str:
    code = name.strip().upper()
    if not code:
        raise ValueError("missing branch")
    return code


class MenuBoard:
    def __init__(self, kitchen):
        self._cache = MenuCache(kitchen)

    async def browse(self, branch: str, language: str = "en") -> Menu:
        locale = language.strip().lower()
        if not locale:
            raise ValueError("missing language")
        return await self._cache.get((branch_code(branch), locale))

    def published(self, branch: str) -> None:
        self._cache.invalidate(branch_code(branch))
