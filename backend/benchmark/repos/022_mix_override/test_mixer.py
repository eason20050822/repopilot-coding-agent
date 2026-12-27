from sound_mixer import Channel, render_mix
from track_settings import Preset, Track

STUDIO = Preset("Untitled", 0.5)


def test_mute_is_per_track():
    tracks = [(Track("Lead", 0), [10, -4]), (Track("Backing"), [4])]
    assert render_mix(tracks, STUDIO) == [
        Channel("Lead", (0, 0)),
        Channel("Backing", (2,)),
    ]


def test_blank_title_uses_original_label():
    assert render_mix([(Track("", 1), [6])], STUDIO) == [Channel("Untitled", (6,))]


def test_missing_metadata_uses_preset():
    assert render_mix([(Track(), [20])], STUDIO) == [Channel("Untitled", (10,))]


def test_explicit_volume_overrides_muted_preset():
    tracks = [(Track("Intro", 0.25), [32])]
    assert render_mix(tracks, Preset("Draft", 0)) == [Channel("Intro", (8,))]


def test_named_track_without_samples():
    assert render_mix([(Track("Room"), [])], STUDIO) == [Channel("Room", ())]
