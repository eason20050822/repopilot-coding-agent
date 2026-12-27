import pytest
from racks import Rack
from transfers import TransferDesk


def test_destination_rejects_twice_then_accepts_and_replay_is_ignored():
    a, b, c = Rack(30, 20), Rack(12, 12), Rack(8)
    desk = TransferDesk({"a": a, "b": b, "c": c})
    with pytest.raises(ValueError):
        desk.move("delivery", "a", "b", 5)
    assert desk.move("out1", "b", "c", 4)
    with pytest.raises(ValueError):
        desk.move("delivery", "a", "b", 5)
    assert (a.count, b.count, c.count) == (20, 8, 4)
    assert desk.move("out2", "b", "c", 1)
    assert desk.move("delivery", "a", "b", 5) is True
    assert desk.move("delivery", "a", "b", 5) is False
    assert (a.count, b.count, c.count) == (15, 12, 5)
