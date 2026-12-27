import pytest

from boarding_desk import BoardingDesk
from flight_manifest import Manifest


def test_manifest_matches_accepted_bookings():
    flight = Manifest(10)
    desk = BoardingDesk(flight)
    assert desk.board_party("X", adults=3, children=1)
    assert desk.board_party("Y", adults=1, children=0)
    assert (flight.adults, flight.children) == (4, 1)


def test_party_size_reduces_inventory():
    desk = BoardingDesk(Manifest(12))
    desk.board_party("X", 2, 3)
    assert desk.seats_left() == 7


def test_scanning_same_booking_twice_is_idempotent():
    desk = BoardingDesk(Manifest(2))
    assert desk.board_party("Q", 1, 1)
    assert not desk.board_party("Q", 1, 1)
    assert desk.seats_left() == 0


def test_rejected_group_can_rebook_without_partial_updates():
    desk = BoardingDesk(Manifest(3))
    with pytest.raises(OverflowError):
        desk.board_party("Q", 2, 2)
    assert desk.seats_left() == 3
    assert desk.board_party("Q", 1, 1)


def test_empty_party_is_rejected():
    desk = BoardingDesk(Manifest(2))
    with pytest.raises(ValueError):
        desk.board_party("A", 0, 0)
    assert not desk.boarded
