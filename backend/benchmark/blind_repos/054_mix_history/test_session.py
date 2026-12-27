import pytest

from session import Session


@pytest.fixture
def take():
    s = Session()
    s.edit(lambda m: m.add("vocal"))
    return s


def test_empty_history():
    session = Session()
    assert not session.undo()
    assert not session.redo()


def test_channel_track_creation(take):
    assert take.undo()
    assert take.board.channels == {}
    assert take.redo()
    assert list(take.board.channels) == ["vocal"]


def test_undo_gain(take):
    take.edit(lambda m: m.set_gain("vocal", -12))
    assert take.undo()
    assert take.board.channels["vocal"].gain == 0
    assert take.redo()
    assert take.board.channels["vocal"].gain == -12


def test_send_history(take):
    take.edit(lambda m: m.set_send("vocal", "hall", 20))
    take.edit(lambda m: m.set_send("vocal", "hall", 35))
    assert take.undo()
    assert take.board.channels["vocal"].sends == {"hall": 20}
    assert take.redo()
    assert take.board.channels["vocal"].sends == {"hall": 35}


def test_new_track_after_undo(take):
    take.edit(lambda m: m.add("snare"))
    assert take.undo()
    take.edit(lambda m: m.add("keys"))
    assert not take.redo()
    assert set(take.board.channels) == {"vocal", "keys"}


def test_rejected_edit_has_no_partial_changes(take):
    def set_levels(m):
        m.set_send("vocal", "room", 25)
        m.set_gain("vocal", 23)

    with pytest.raises(ValueError):
        take.edit(set_levels)
    assert take.board.channels["vocal"].sends == {}
    assert take.undo()
    assert not take.board.channels


def test_rejected_edit_retains_redo(take):
    take.undo()
    with pytest.raises(ValueError):
        take.edit(lambda m: m.add(""))
    assert take.redo()
    assert "vocal" in take.board.channels


def test_independent_send_levels(take):
    take.edit(lambda m: m.add("bass"))
    take.edit(lambda m: m.set_send("bass", "hall", 100))
    assert take.board.channels["bass"].sends == {"hall": 100}
    assert take.board.channels["vocal"].sends == {}


def test_track_name_uniqueness(take):
    with pytest.raises(ValueError):
        take.edit(lambda m: m.add("vocal"))
    assert list(take.board.channels) == ["vocal"]
