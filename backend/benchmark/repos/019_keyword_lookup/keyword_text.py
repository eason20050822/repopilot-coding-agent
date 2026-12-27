from dataclasses import dataclass
from unicodedata import normalize


def key_for(label: str) -> str:
    compact = " ".join(label.split())
    if not compact:
        raise ValueError("Empty keyword")
    return normalize("NFC", compact).lower()


@dataclass(frozen=True)
class Match:
    label: str
    records: tuple[int, ...]
