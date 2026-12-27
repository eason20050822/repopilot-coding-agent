import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    retries: int
    start_delay: int


def read_count(value: object, low: int, high: int) -> int:
    if not isinstance(value, int):
        raise ValueError("Expected a JSON integer")
    if not low <= value <= high:
        raise ValueError("Outside permitted range")
    return value


def parse_policy(payload: str) -> Policy:
    raw = json.loads(payload)
    if not isinstance(raw, dict):
        raise ValueError("Expected an object")
    return Policy(
        read_count(raw.get("retries", 3), 0, 8),
        read_count(raw.get("start_delay", 1), 1, 60),
    )
