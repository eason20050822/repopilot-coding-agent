import pytest

from crew_roster import ShiftRoster
from shift_dispatch import DispatchBoard


def test_walk_ins_appear_on_the_open_board():
    roster = ShiftRoster()
    board = DispatchBoard(roster)
    roster.check_in(" b3 ", " Ty ")
    roster.check_in("C7", "amy")
    assert board.lookup("b3") == "Ty"
    assert board.directory() == ["amy (C7)", "Ty (B3)"]


def test_handover_reassigns_badges_and_retires_old_ones():
    roster = ShiftRoster()
    roster.replace_shift([("A1", "Mila"), ("B2", "Finn")])
    board = DispatchBoard(roster)
    roster.replace_shift([("a1", "Pat"), ("C3", "Lee")])
    assert board.lookup("A1") == "Pat"
    assert board.lookup("B2") is None
    assert board.lookup("C3") == "Lee"
    assert board.directory() == ["Lee (C3)", "Pat (A1)"]


def test_closing_shift_clears_every_display():
    roster = ShiftRoster()
    roster.check_in("X4", "Sam")
    boards = [DispatchBoard(roster), DispatchBoard(roster)]
    roster.replace_shift([])
    for board in boards:
        assert board.directory() == []
        assert board.lookup("X4") is None


def test_invalid_replacement_preserves_the_current_shift():
    roster = ShiftRoster()
    roster.check_in("Y1", "Jon")
    board = DispatchBoard(roster)
    with pytest.raises(ValueError):
        roster.replace_shift([("A2", "Rose"), (" a2 ", "Nia")])
    assert board.directory() == ["Jon (Y1)"]
    assert dict(roster.on_duty) == {"Y1": "Jon"}


def test_duty_listing_is_read_only():
    roster = ShiftRoster()
    with pytest.raises(TypeError):
        roster.on_duty["A4"] = "Ira"
