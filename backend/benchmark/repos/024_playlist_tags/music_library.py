from dataclasses import dataclass

from music_filters import Filters


@dataclass(frozen=True)
class Song:
    title: str
    tags: tuple[str, ...]

    def normalized_tags(self) -> frozenset[str]:
        return frozenset(tag.strip().casefold() for tag in self.tags)


def select_tracks(catalog: list[Song], filters: Filters) -> list[str]:
    selected = []
    for song in catalog:
        if filters.matches(song.normalized_tags()):
            selected.append(song.title)
    return selected
