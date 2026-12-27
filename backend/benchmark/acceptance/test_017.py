import pytest
from episode_import import Episode, load_episode


def test_colons_at_title_edges_and_in_audio_survive_together():
    url = "https://radio.example:9443/mix?t=01:09"
    descriptor = f"Audio: {url} \r\n TITLE :: Live : \r\nDuration: 69"
    assert load_episode(descriptor) == Episode(": Live :", url, 69)


def test_duplicate_audio_with_a_url_is_still_a_repeated_field():
    descriptor = "Title: Mix\nAudio: first.mp3\n aUdIo : https://radio.example:8000/latest"
    with pytest.raises(ValueError, match="Repeated"):
        load_episode(descriptor)
