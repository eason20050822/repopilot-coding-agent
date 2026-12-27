from music_filters import Filters
from music_library import Song, select_tracks

SONGS = [
    Song("Rain", ("stereo", "live", " Jazz ")),
    Song("Dawn", ("stereo", "folk")),
    Song("Glow", ("live", "stereo", "jazz", "soul")),
    Song("River", ("mono", "folk", "live")),
]


def test_alternative_styles_preserve_album_order():
    assert select_tracks(SONGS, Filters(styles=("folk", "soul"))) == ["Dawn", "Glow", "River"]


def test_styles_do_not_relax_required_format():
    query = Filters(("stereo", "live"), ("jazz", "folk"))
    assert select_tracks(SONGS, query) == ["Rain", "Glow"]


def test_all_required_formats_must_match():
    assert select_tracks(SONGS, Filters(("live", "stereo"))) == ["Rain", "Glow"]


def test_empty_search_keeps_every_track():
    assert select_tracks(SONGS, Filters()) == ["Rain", "Dawn", "Glow", "River"]


def test_one_style_may_match_mixed_case_input():
    assert select_tracks(SONGS, Filters(styles=("jazz",))) == ["Rain", "Glow"]


def test_absent_style():
    assert select_tracks(SONGS, Filters(styles=("opera",))) == []
