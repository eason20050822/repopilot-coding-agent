import pytest
from inventory import Inventory, Shortage
from rentals import HireDesk


def test_rejected_swap_then_valid_revision_with_another_hirer():
    stock = Inventory({"mic": 5, "light": 1, "reel": 2})
    desk = HireDesk(stock)
    desk.reserve("a", {"mic": 2, "light": 1})
    desk.reserve("b", {"mic": 2})
    with pytest.raises(Shortage):
        desk.revise("a", {"reel": 2, "mic": 4})
    assert [stock.available(k) for k in ("mic", "light", "reel")] == [1, 0, 2]
    assert desk.booking("a") == {"mic": 2, "light": 1}
    desk.revise("a", {"mic": 3, "reel": 1})
    assert [stock.available(k) for k in ("mic", "light", "reel")] == [0, 1, 1]
    desk.cancel("a")
    assert stock.available("mic") == 3
    assert desk.booking("b") == {"mic": 2}


def test_unknown_reference_is_not_created():
    desk = HireDesk(Inventory({"mic": 1}))
    with pytest.raises(KeyError):
        desk.revise("missing", {"mic": 1})
    assert desk.inventory.available("mic") == 1
