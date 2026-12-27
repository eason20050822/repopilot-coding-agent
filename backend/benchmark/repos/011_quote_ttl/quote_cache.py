from dataclasses import dataclass


@dataclass(frozen=True)
class StoredQuote:
    cents: int
    expires_at: int

    def valid_at(self, now: int) -> bool:
        return now <= self.expires_at


class QuoteCache:
    def __init__(self, lifetime: int):
        if lifetime < 0:
            raise ValueError("Negative quote lifetime")
        self.lifetime = lifetime
        self.records: dict[str, StoredQuote] = {}

    def lookup(self, route: str, now: int) -> int | None:
        record = self.records.get(route)
        if record is None or not record.valid_at(now):
            return None
        return record.cents

    def put(self, route: str, cents: int, now: int) -> None:
        self.records[route] = StoredQuote(cents, now + self.lifetime)
