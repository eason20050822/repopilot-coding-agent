from dataclasses import dataclass


@dataclass(frozen=True)
class Preset:
    label: str
    volume: float


@dataclass(frozen=True)
class Track:
    title: str | None = None
    volume: float | None = None


def settings_for(track: Track, preset: Preset) -> Preset:
    label = track.title or preset.label
    volume = track.volume or preset.volume
    return Preset(label, volume)
