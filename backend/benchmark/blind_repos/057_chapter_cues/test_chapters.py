import pytest

from chapters import Chapter, chapters
from timecode import milliseconds


def test_short_fraction_on_chapter_break():
    result = chapters(["00:00:00 Welcome", "00:01:02.4 First song"], 75000)
    assert result == [Chapter("Welcome", 0, 62400), Chapter("First song", 62400, 75000)]


def test_hundredths_with_leading_zero():
    assert milliseconds("00:00:09.03") == 9030


def test_full_precision():
    assert milliseconds("01:02:03.004") == 3723004


def test_no_fraction():
    assert milliseconds("00:59:59") == 3599000


def test_chapter_titles_and_empty_lines():
    assert chapters(["   ", "  00:00:00.001   Opening  credits  "], 200) == [
        Chapter("Opening  credits", 1, 200)
    ]


def test_end_of_audio_is_outside():
    with pytest.raises(ValueError):
        chapters(["00:00:02 End"], 2000)


def test_repeated_cue_rejected():
    with pytest.raises(ValueError):
        chapters(["00:00:01 One", "00:00:01.000 Two"], 3000)


def test_invalid_times():
    for value in ["00:60:00", "00:00:61", "00:00:01.", "00:00:00.1234", "00:12"]:
        with pytest.raises(ValueError):
            milliseconds(value)
