import pytest

from inventory import Inventory, Shortage
from rentals import HireDesk


def test_add_unavailable_microphone():
    stock = Inventory({"tripod": 3, "mic": 1})
    desk = HireDesk(stock)
    desk.reserve("studio", {"mic": 1})
    desk.reserve("news", {"tripod": 2})
    with pytest.raises(Shortage):
        desk.revise("news", {"tripod": 2, "mic": 1})
    assert desk.booking("news") == {"tripod": 2}
    assert stock.available("tripod") == 1
    assert stock.available("mic") == 0


def test_invalid_revision_keeps_stock():
    stock = Inventory({"lens": 4})
    desk = HireDesk(stock)
    desk.reserve("a", {"lens": 3})
    with pytest.raises(ValueError):
        desk.revise("a", {"lens": 0})
    assert stock.available("lens") == 1


def test_increase_to_full_capacity():
    stock = Inventory({"lens": 4})
    desk = HireDesk(stock)
    desk.reserve("a", {"lens": 3})
    desk.revise("a", {"lens": 4})
    assert desk.booking("a") == {"lens": 4}
    assert stock.available("lens") == 0


def test_swap_and_cancel():
    stock = Inventory({"lens": 3, "stand": 4})
    desk = HireDesk(stock)
    desk.reserve("a", {"lens": 2})
    desk.revise("a", {"stand": 3})
    assert stock.available("lens") == 3
    assert stock.available("stand") == 1
    desk.cancel("a")
    assert stock.available("stand") == 4


def test_failed_initial_request():
    stock = Inventory({"lens": 2})
    desk = HireDesk(stock)
    with pytest.raises(Shortage):
        desk.reserve("a", {"lens": 1, "lamp": 1})
    assert stock.available("lens") == 2
    with pytest.raises(KeyError):
        desk.booking("a")


def test_caller_cannot_edit_booking_in_place():
    desk = HireDesk(Inventory({"lens": 2}))
    items = {"lens": 1}
    desk.reserve("a", items)
    items.clear()
    desk.booking("a").clear()
    assert desk.booking("a") == {"lens": 1}
