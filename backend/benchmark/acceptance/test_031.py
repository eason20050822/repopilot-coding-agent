import pytest
from group_holds import HoldDesk
from venue_inventory import SeatInventory, SoldOut


def test_late_failure_is_repeatable_with_other_groups_and_reused_seats():
    inv = SeatInventory({letter: 4 for letter in "abcd"})
    desk = HoldDesk(inv)
    desk.reserve("A", [("a", 1), ("b", 2)])
    desk.reserve("B", [("b", 2), ("c", 3)])
    before = {k: inv.remaining(k) for k in "abcd"}
    for last, error in [(("c", 2), SoldOut), (("z", 1), KeyError)] * 4:
        with pytest.raises(error):
            desk.reserve("A", iter([("b", 1), ("a", 3), ("b", 1), ("d", 4), last]))
        assert {k: inv.remaining(k) for k in "abcd"} == before
        assert desk.held("A") == {"a": 1, "b": 2}
        assert desk.held("B") == {"b": 2, "c": 3}
    desk.reserve("A", [("c", 1), ("b", 2)])
    assert desk.cancel("B") and desk.cancel("A")
    assert all(inv.remaining(k) == 4 for k in "abcd")
