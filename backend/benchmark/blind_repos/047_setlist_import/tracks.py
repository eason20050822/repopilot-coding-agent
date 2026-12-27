from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    title: str
    tempo: int | None
    encore: bool


def read_tempo(value):
    if value is None:
        return None
    if not isinstance(value, int) or not 1 <= value <= 300:
        raise ValueError("invalid tempo")
    return value


def read_track(row):
    if not isinstance(row, dict):
        raise ValueError("expected a track")
    title = row.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("missing title")
    encore = row.get("encore", False)
    if not isinstance(encore, bool):
        raise ValueError("invalid encore flag")
    return Track(title.strip(), read_tempo(row.get("tempo")), encore)
