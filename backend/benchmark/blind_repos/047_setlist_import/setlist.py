import json

from tracks import read_track


def load_set(text):
    rows = json.loads(text)
    if not isinstance(rows, list):
        raise ValueError("expected a set list")
    tracks = []
    for position, row in enumerate(rows, 1):
        try:
            tracks.append(read_track(row))
        except ValueError as exc:
            raise ValueError(f"track {position}: {exc}") from exc
    return tracks
