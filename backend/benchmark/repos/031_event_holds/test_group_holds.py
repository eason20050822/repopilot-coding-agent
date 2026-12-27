import pytest

from group_holds import HoldDesk
from venue_inventory import SeatInventory, SoldOut


@pytest.fixture
def box_office():
    inventory = SeatInventory({"floor": 8, "circle": 4, "box": 2})
    return HoldDesk(inventory), inventory


def test_multiple_lines_for_one_section_count_together(box_office):
    desk, inventory = box_office
    desk.reserve("school", [("floor", 3), ("circle", 2), ("floor", 4)])
    assert desk.held("school") == {"floor": 7, "circle": 2}
    assert inventory.remaining("floor") == 1
    assert inventory.remaining("circle") == 2


def test_replacement_reuses_own_seats_and_releases_omitted_sections(box_office):
    desk, inventory = box_office
    desk.reserve("choir", [("floor", 7), ("box", 1)])
    desk.reserve("choir", [("floor", 8), ("circle", 2)])
    assert desk.held("choir") == {"floor": 8, "circle": 2}
    assert inventory.remaining("floor") == 0
    assert inventory.remaining("box") == 2
    assert inventory.remaining("circle") == 2


def test_rejected_new_group_does_not_consume_any_seats(box_office):
    desk, inventory = box_office
    with pytest.raises(SoldOut):
        desk.reserve("team", [("box", 2), ("circle", 3), ("circle", 2)])
    assert desk.held("team") == {}
    assert inventory.remaining("box") == 2
    assert inventory.remaining("circle") == 4


def test_failed_change_keeps_both_groups_accounted_for(box_office):
    desk, inventory = box_office
    desk.reserve("tour", [("floor", 5), ("circle", 1)])
    desk.reserve("club", [("floor", 2)])
    with pytest.raises(SoldOut):
        desk.reserve("tour", [("box", 1), ("floor", 7)])
    assert desk.held("tour") == {"floor": 5, "circle": 1}
    assert desk.held("club") == {"floor": 2}
    assert inventory.remaining("floor") == 1
    assert inventory.remaining("circle") == 3
    assert inventory.remaining("box") == 2
    assert desk.cancel("tour")
    assert inventory.remaining("floor") == 6


def test_unknown_section_leaves_an_existing_hold_usable(box_office):
    desk, inventory = box_office
    desk.reserve("band", [("box", 2)])
    with pytest.raises(KeyError):
        desk.reserve("band", [("circle", 1), ("balcony", 1)])
    assert inventory.remaining("box") == 0
    assert inventory.remaining("circle") == 4
    assert desk.held("band") == {"box": 2}


def test_cancel_returns_seats_only_once(box_office):
    desk, inventory = box_office
    desk.reserve("class", [("floor", 6)])
    assert desk.cancel("class")
    assert not desk.cancel("class")
    assert desk.held("class") == {}
    assert inventory.remaining("floor") == 8


def test_bad_quantity_is_rejected_before_changing_a_hold(box_office):
    desk, inventory = box_office
    desk.reserve("club", [("circle", 3)])
    with pytest.raises(ValueError):
        desk.reserve("club", [("circle", 1), ("box", 0)])
    assert inventory.remaining("circle") == 1
    assert desk.held("club") == {"circle": 3}
