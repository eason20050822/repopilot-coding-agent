import pytest

from episode_import import Episode, load_episode


def test_audio_url_with_port():
    url = "https://media.example:8443/file.ogg?at=02:14"
    assert load_episode(f"Title: Maps\nAudio: {url}").audio == url


def test_title_preserves_inner_punctuation_and_spaces():
    row = "  Title :  A:  B : C  \nAudio: news.ogg"
    assert load_episode(row).title == "A:  B : C"


def test_defaults_and_comments():
    row = " # editorial\n\n TITLE: Morning Mix\n Audio : mix.ogg "
    assert load_episode(row) == Episode("Morning Mix", "mix.ogg", 0)


def test_repeated_key():
    with pytest.raises(ValueError, match="Repeated"):
        load_episode("Title: First\ntitle: Second\nAudio: 02.ogg")


def test_negative_duration():
    with pytest.raises(ValueError, match="Negative"):
        load_episode("Title: A\nAudio: a.mp3\nDuration: -3")


def test_missing_audio():
    with pytest.raises(ValueError, match="Missing"):
        load_episode("Title: Lost recording")
