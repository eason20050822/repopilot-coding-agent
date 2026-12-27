import pytest

from captions import Cue, Track
from history import Checkpoints


def test_restore_previous_text():
    track = Track([Cue(1, 10, "Hello")])
    history = Checkpoints()
    history.save("rough", track)
    track.revise(0, "Hello!")
    assert history.open("rough").cues[0].text == "Hello"


def test_multiple_timelines_are_independent():
    track = Track([Cue(35, 90, "Ready")])
    history = Checkpoints()
    history.save("early", track)
    track.shift(12)
    history.save("late", track)
    assert history.open("early").cues == [Cue(35, 90, "Ready")]
    assert history.open("late").cues == [Cue(47, 102, "Ready")]


def test_append_after_save():
    history = Checkpoints()
    track = Track()
    history.save("blank", track)
    track.append(10, 20, "Go")
    assert history.open("blank").cues == []


def test_open_returns_editable_copy():
    history = Checkpoints()
    history.save("seed", Track([Cue(0, 10, "OK")]))
    draft = history.open("seed")
    draft.revise(0, "Okay")
    assert history.open("seed").cues[0].text == "OK"


def test_label_order_and_uniqueness():
    history = Checkpoints()
    for name in ["beta", "alpha"]:
        history.save(name, Track())
    with pytest.raises(ValueError):
        history.save("beta", Track())
    assert history.labels() == ["beta", "alpha"]


def test_invalid_shift_is_rejected():
    track = Track([Cue(1, 5, "One")])
    with pytest.raises(ValueError):
        track.shift(-2)
    assert track.cues == [Cue(1, 5, "One")]
