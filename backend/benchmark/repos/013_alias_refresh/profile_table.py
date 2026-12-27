def canonical(handle: str) -> str:
    key = handle.strip().casefold()
    if not key:
        raise ValueError("Profile handle required")
    return key


class ProfileTable:
    def __init__(self, entries: dict[str, str]):
        self.entries = {canonical(k): v for k, v in entries.items()}
        self.reads = 0

    async def read(self, key: str) -> str:
        self.reads += 1
        return self.entries[key]

    async def update(self, key: str, name: str) -> None:
        if key not in self.entries:
            raise KeyError(key)
        if not name.strip():
            raise ValueError("Empty display name")
        self.entries[key] = name.strip()
