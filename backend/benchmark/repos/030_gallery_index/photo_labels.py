from collections.abc import Iterable


def label_key(label: str) -> str:
    return " ".join(label.casefold().split())


class LabelIndex:
    def __init__(self):
        self._members: dict[str, set[str]] = {}

    def add(self, photo_id: str, labels: Iterable[str]) -> None:
        for label in labels:
            self._members.setdefault(label, set()).add(photo_id)

    def remove(self, photo_id: str, labels: Iterable[str]) -> None:
        for label in labels:
            group = self._members[label]
            group.remove(photo_id)
            if not group:
                del self._members[label]

    def matching(self, label: str) -> set[str]:
        return set(self._members.get(label_key(label), ()))

    def counts(self) -> dict[str, int]:
        return {label: len(ids) for label, ids in self._members.items()}
