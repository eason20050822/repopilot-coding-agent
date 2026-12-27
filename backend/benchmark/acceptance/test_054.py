from session import Session


def test_partial_replay_then_an_alternate_mix():
    s = Session()
    s.edit(lambda m: m.add("lead"))
    s.edit(lambda m: m.set_send("lead", "cave", 70))
    s.edit(lambda m: m.set_gain("lead", -3))
    s.edit(lambda m: m.set_send("lead", "echo", 5))
    assert s.undo() and s.undo() and s.undo()
    assert s.redo()
    assert s.board.channels["lead"].sends == {"cave": 70}
    assert s.board.channels["lead"].gain == 0
    s.edit(lambda m: m.set_send("lead", "cave", 42))
    assert not s.redo()
    assert s.undo()
    assert s.board.channels["lead"].sends == {"cave": 70}


def test_new_edit_discards_the_entire_future():
    s = Session()
    for name in ["piano", "violin", "flute"]:
        s.edit(lambda m, name=name: m.add(name))
    assert s.undo() and s.undo()
    s.edit(lambda m: m.add("oboe"))
    assert not s.redo()
    assert set(s.board.channels) == {"piano", "oboe"}
