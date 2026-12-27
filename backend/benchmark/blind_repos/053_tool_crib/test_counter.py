import pytest

from counter import ToolDesk


@pytest.fixture
def desk():
    return ToolDesk({"S2": "saw", "D1": "drill", "L9": "level"})


def test_print_checklist_by_asset_tag(desk):
    desk.issue("S2", "Red")
    desk.issue("D1", "Red")
    assert desk.checklist("Red") == ["D1 drill", "S2 saw"]


def test_transfer_between_work_sites(desk):
    desk.issue("D1", "Red")
    desk.issue("S2", "Red")
    desk.issue("L9", "Blue")
    desk.hand_over("D1", "Red", "Blue")
    assert desk.checklist("Blue") == ["D1 drill", "L9 level"]
    assert desk.checklist("Red") == ["S2 saw"]


def test_return_after_a_handover(desk):
    desk.issue("D1", "Red")
    desk.hand_over("D1", "Red", "Blue")
    desk.check_in("D1")
    assert desk.checklist("Blue") == desk.checklist("Red") == []


def test_new_checkout_after_return(desk):
    desk.issue("L9", "Blue")
    desk.check_in("L9")
    desk.issue("L9", "Red")
    assert desk.checklist("Red") == ["L9 level"]
    assert desk.checklist("Blue") == []


def test_wrong_sender_has_no_effect(desk):
    desk.issue("S2", "Red")
    with pytest.raises(ValueError):
        desk.hand_over("S2", "Blue", "Green")
    assert desk.checklist("Red") == ["S2 saw"]


def test_reject_invalid_receiver_before_moving(desk):
    desk.issue("D1", "Red")
    with pytest.raises(ValueError):
        desk.hand_over("D1", "Red", " ")
    assert desk.checklist("Red") == ["D1 drill"]


def test_cannot_double_issue(desk):
    desk.issue("L9", "Blue")
    with pytest.raises(ValueError):
        desk.issue("L9", "Red")


def test_unknown_asset(desk):
    with pytest.raises(KeyError):
        desk.issue("Z5", "Red")
