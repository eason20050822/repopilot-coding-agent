from boarding_desk import BoardingDesk
from flight_manifest import Manifest


def test_last_mixed_group_adds_to_existing_manifest_exactly_once():
    flight = Manifest(capacity=9, adults=4, children=1)
    desk = BoardingDesk(flight)
    assert desk.board_party("family", adults=1, children=3)
    assert not desk.board_party("family", adults=1, children=3)
    assert desk.seats_left() == 0
    assert (flight.adults, flight.children) == (5, 4)
