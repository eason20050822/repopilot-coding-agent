from meeting_plan import Meeting, minimum_rooms


def test_two_departures_free_space_for_three_arrivals_during_a_long_meeting():
    slots = [
        Meeting("tower", 0, 60),
        Meeting("tower", 10, 20),
        Meeting("tower", 15, 15),
        Meeting("tower", 30, 5),
        Meeting("tower", 30, 10),
        Meeting("tower", 30, 15),
    ]
    assert minimum_rooms(slots) == {"tower": 4}
