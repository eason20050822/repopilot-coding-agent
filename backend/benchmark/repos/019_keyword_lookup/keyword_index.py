from keyword_text import Match, key_for


class KeywordIndex:
    """Store unique record ids under their first-seen keyword spelling."""

    def __init__(self):
        self._labels: dict[str, str] = {}
        self._records: dict[str, set[int]] = {}

    def add(self, label: str, record: int) -> None:
        key = key_for(label)
        self._labels.setdefault(key, label.strip())
        self._records.setdefault(key, set()).add(record)

    def search(self, label: str) -> Match | None:
        key = key_for(label)
        if key not in self._labels:
            return None
        records = sorted(self._records[key])
        return Match(self._labels[key], tuple(records))
