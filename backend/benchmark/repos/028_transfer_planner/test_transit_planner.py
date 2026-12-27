import pytest

from transit_fares import Ride
from transit_planner import TransitPlanner


def airport_network():
    return [
        Ride("Port", "Mall", 90),
        Ride("Mall", "Union", 80),
        Ride("Port", "Union", 300),
        Ride("Union", "Airport", 200),
    ]


def test_direct_only():
    planner = TransitPlanner(airport_network())
    assert planner.quote("Port", "Union", 0) == 300
    assert planner.quote("Port", "Airport", 0) is None


def test_one_transfer_to_airport():
    planner = TransitPlanner(airport_network())
    assert planner.quote("Port", "Airport", 1) == 500


def test_two_transfers_unlock_a_cheaper_fare():
    planner = TransitPlanner(airport_network())
    assert planner.quote("Port", "Airport", 2) == 370


def test_nonstop_is_not_always_the_best_option():
    planner = TransitPlanner(airport_network() + [Ride("Port", "Airport", 850)])
    assert planner.quote("Port", "Airport", 1) == 500


def test_equal_fares_to_a_shared_interchange():
    planner = TransitPlanner([
        Ride("Port", "Mall", 60),
        Ride("Mall", "Park", 60),
        Ride("Park", "Union", 180),
        Ride("Port", "Market", 250),
        Ride("Market", "Union", 50),
        Ride("Union", "Airport", 100),
    ])
    assert planner.quote("Port", "Airport", 2) == 400


def test_free_shuttle_loop_does_not_connect_separate_lines():
    planner = TransitPlanner([
        Ride("Mill", "Park", 0),
        Ride("Park", "Mill", 0),
        Ride("Farm", "Airport", 100),
    ])
    assert planner.quote("Mill", "Airport", 5) is None


def test_same_station():
    assert TransitPlanner([]).quote("Mall", "Mall", 0) == 0


def test_negative_transfer_limit_rejected():
    with pytest.raises(ValueError):
        TransitPlanner(airport_network()).quote("Port", "Mall", -1)
