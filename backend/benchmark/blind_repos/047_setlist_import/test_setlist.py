import pytest

from setlist import load_set
from tracks import Track


def test_import_flag_in_tempo_column():
    with pytest.raises(ValueError, match="track 2: invalid tempo"):
        load_set('[{"title":"A"}, {"title":"B","tempo":true}]')


def test_minimum_and_maximum_tempos():
    tracks = load_set('[{"title":"A","tempo":1},{"title":"B","tempo":300}]')
    assert [track.tempo for track in tracks] == [1, 300]


def test_free_time_and_encore():
    result = load_set('[{"title":" Finale ","tempo":null,"encore":true}]')
    assert result == [Track("Finale", None, True)]


def test_omitted_tempo():
    assert load_set('[{"title":"Solo"}]') == [Track("Solo", None, False)]


def test_string_tempo_rejected():
    with pytest.raises(ValueError, match="invalid tempo"):
        load_set('[{"title":"Intro","tempo":"120"}]')


def test_too_fast():
    with pytest.raises(ValueError, match="invalid tempo"):
        load_set('[{"title":"Outro","tempo":301}]')
