from datetime import datetime, timedelta

from platform_slots import Slot
from station_display import departure_board


def test_midnight_handover_to_canceled_service_clears_only_its_platform():
    midnight = datetime(2026, 1, 1)
    before = midnight - timedelta(minutes=5)
    after = midnight + timedelta(minutes=5)
    slots = [
        Slot("A", 1, before, midnight),
        Slot("B", 1, midnight, after, canceled=True),
        Slot("C", 2, before, after),
    ]
    last_instant = midnight - timedelta(microseconds=1)
    assert departure_board(slots, last_instant) == {1: ["A"], 2: ["C"]}
    assert departure_board(slots, midnight) == {2: ["C"]}
