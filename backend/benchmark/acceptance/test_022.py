from sound_mixer import Channel, render_mix
from track_settings import Preset, Track


def test_untitled_tracks_can_inherit_the_label_without_inheriting_volume():
    tracks = [
        (Track("", 0.0), [8, -4]),
        (Track(volume=0.0), [8, -4]),
        (Track(), [8, -4]),
    ]
    assert render_mix(tracks, Preset("Room", 0.75)) == [
        Channel("Room", (0, 0)),
        Channel("Room", (0, 0)),
        Channel("Room", (6, -3)),
    ]
