from dataclasses import dataclass

from track_settings import Preset, Track, settings_for


@dataclass(frozen=True)
class Channel:
    label: str
    samples: tuple[int, ...]


def render_mix(tracks: list[tuple[Track, list[int]]], preset: Preset) -> list[Channel]:
    mix = []
    for track, samples in tracks:
        settings = settings_for(track, preset)
        output = tuple(round(sample * settings.volume) for sample in samples)
        mix.append(Channel(settings.label, output))
    return mix
