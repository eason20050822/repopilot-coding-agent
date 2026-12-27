import pytest
from crew_roster import ShiftRoster
from shift_dispatch import DispatchBoard


def test_chain_of_handoffs_and_exception_mid_iteration():
    roster = ShiftRoster()
    first = DispatchBoard(roster)
    roster.replace_shift([("xa", "Lin")])
    second = DispatchBoard(roster)

    def incomplete():
        yield "ya", "Yu"
        raise RuntimeError("interrupted")

    with pytest.raises(RuntimeError):
        roster.replace_shift(incomplete())
    for board in (first, second):
        assert board.directory() == ["Lin (XA)"]
    roster.replace_shift([("XA ", "Zoe"), ("ya", "An")])
    roster.check_in("zb", "An")
    assert first.directory() == second.directory() == ["An (YA)", "An (ZB)", "Zoe (XA)"]
