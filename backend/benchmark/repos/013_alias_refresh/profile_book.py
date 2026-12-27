from profile_table import ProfileTable, canonical


class ProfileBook:
    def __init__(self, table: ProfileTable):
        self.table = table
        self.cache: dict[str, str] = {}

    async def display(self, handle: str) -> str:
        key = canonical(handle)
        if key not in self.cache:
            self.cache[key] = await self.table.read(key)
        return self.cache[key]

    async def rename(self, handle: str, name: str) -> None:
        key = canonical(handle)
        await self.table.update(key, name)
        self.cache.pop(handle, None)
