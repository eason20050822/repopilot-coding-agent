from music_filters import Filters
from music_library import Song, select_tracks


def test_last_style_alone_suffices_only_with_all_required_formats():
    songs = [
        Song("Solo", ("stereo", "live", " BLUES ")),
        Song("Studio", ("stereo", "rock", "folk", "blues")),
        Song("Spoken", ("stereo", "live")),
        Song("Medley", ("live", "stereo", "folk", "blues")),
    ]
    query = Filters(required=("stereo", "live"), styles=("rock", "folk", "blues"))
    assert select_tracks(songs, query) == ["Solo", "Medley"]
