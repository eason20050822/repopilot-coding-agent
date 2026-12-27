from dataclasses import dataclass

from episode_fields import parse_descriptor


@dataclass(frozen=True)
class Episode:
    title: str
    audio: str
    seconds: int


def load_episode(descriptor: str) -> Episode:
    fields = parse_descriptor(descriptor.splitlines())
    if missing := {"audio", "title"} - fields.keys():
        raise ValueError(f"Missing {sorted(missing)}")
    seconds = int(fields.get("duration", "0"))
    if seconds < 0:
        raise ValueError("Negative duration")
    return Episode(fields["title"], fields["audio"], seconds)
