from policy_cache import PolicyCache


def team_key(name: str) -> str:
    key = name.strip().casefold()
    if not key:
        raise ValueError("Missing team")
    return key


class UploadGuard:
    def __init__(self, fetch_limit):
        self._policies = PolicyCache(fetch_limit)

    async def allows(self, team: str, size_bytes: int) -> bool:
        if size_bytes < 0:
            raise ValueError("Negative file size")
        limit = await self._policies.get(team_key(team))
        return size_bytes <= limit

    def policy_changed(self, team: str) -> None:
        self._policies.invalidate(team_key(team))
