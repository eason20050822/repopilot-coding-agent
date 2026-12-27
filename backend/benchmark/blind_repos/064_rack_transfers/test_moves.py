import pytest

from racks import Rack
from transfers import TransferDesk


def test_no_inventory_lost_if_target_cannot_receive():
    a, b = Rack(10, 6), Rack(4, 3)
    desk = TransferDesk({"a": a, "b": b})
    with pytest.raises(ValueError):
        desk.move("t1", "a", "b", 2)
    assert (a.count, b.count) == (6, 3)


def test_reuse_slip_after_restocking():
    a, b = Rack(8, 1), Rack(5)
    desk = TransferDesk({"a": a, "b": b})
    with pytest.raises(ValueError):
        desk.move("t2", "a", "b", 3)
    a.put(2)
    assert desk.move("t2", "a", "b", 3) is True
    assert (a.count, b.count) == (0, 3)


def test_successful_replay_when_origin_empty():
    a, b = Rack(5, 2), Rack(2)
    desk = TransferDesk({"a": a, "b": b})
    assert desk.move("t3", "a", "b", 2) is True
    assert desk.move("t3", "a", "b", 2) is False
    assert (a.count, b.count) == (0, 2)


def test_two_distinct_slips_with_same_contents():
    a, b = Rack(10, 6), Rack(4)
    desk = TransferDesk({"a": a, "b": b})
    for slip in ("one", "two"):
        assert desk.move(slip, "a", "b", 2)
    assert (a.count, b.count) == (2, 4)


def test_reject_same_rack_alias():
    rack = Rack(5, 4)
    desk = TransferDesk({"left": rack, "right": rack})
    with pytest.raises(ValueError):
        desk.move("t4", "left", "right", 2)
    assert rack.count == 4


def test_unknown_destination():
    a = Rack(7, 4)
    with pytest.raises(KeyError):
        TransferDesk({"a": a}).move("t5", "a", "x", 2)
    assert a.count == 4


def test_zero_quantity():
    a, b = Rack(5, 2), Rack(2)
    with pytest.raises(ValueError):
        TransferDesk({"a": a, "b": b}).move("t6", "a", "b", 0)
    assert (a.count, b.count) == (2, 0)
