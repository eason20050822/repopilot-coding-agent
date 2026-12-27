import pytest
from chapters import Chapter, chapters


def test_different_precision_between_tracks():
    rows = ["00:00:00.7 Intro", "00:00:00.74 Verse", "00:00:00.741 Vocal"]
    assert chapters(rows, 805) == [
        Chapter("Intro", 700, 740),
        Chapter("Verse", 740, 741),
        Chapter("Vocal", 741, 805),
    ]


def test_same_position_with_different_precision_is_duplicate():
    with pytest.raises(ValueError):
        chapters(["00:00:00.02 Cue", "00:00:00.020 Other"], 600)
