from collections.abc import Iterable
from dataclasses import dataclass

from photo_labels import LabelIndex, label_key


@dataclass(frozen=True)
class Photo:
    photo_id: str
    title: str
    labels: frozenset[str]


class Gallery:
    def __init__(self):
        self._photos: dict[str, Photo] = {}
        self._index = LabelIndex()

    def publish(self, photo_id: str, title: str, labels: Iterable[str]) -> Photo:
        if not photo_id.strip() or not title.strip():
            raise ValueError("a photo needs an ID and title")
        keys = frozenset(label_key(tag) for tag in labels if tag.strip())
        photo = Photo(photo_id, title.strip(), keys)
        self._photos[photo_id] = photo
        self._index.add(photo_id, keys)
        return photo

    def withdraw(self, photo_id: str) -> None:
        photo = self._photos.pop(photo_id)
        self._index.remove(photo_id, photo.labels)

    def search(self, label: str) -> list[Photo]:
        matches = (self._photos[key] for key in self._index.matching(label))
        return sorted(matches, key=lambda p: (p.title.casefold(), p.photo_id))

    def sidebar(self) -> dict[str, int]:
        return self._index.counts()
