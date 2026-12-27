from counter import ToolDesk


def test_circular_handover_then_reissue():
    desk = ToolDesk({"T3": "tape", "T4": "tape"})
    desk.issue("T3", "East")
    desk.issue("T4", "North")
    for src, dst in [("East", "North"), ("North", "West"), ("West", "East")]:
        desk.hand_over("T3", src, dst)
    assert desk.checklist("East") == ["T3 tape"]
    assert desk.checklist("North") == ["T4 tape"]
    assert not desk.checklist("West")
    desk.check_in("T3")
    desk.issue("T3", "South")
    assert not desk.checklist("East")
    assert desk.checklist("South") == ["T3 tape"]
