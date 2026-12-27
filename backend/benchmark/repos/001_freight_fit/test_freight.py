import pytest

from freight import Parcel, book_freight
from tariffs import Offer

OFFERS = [
    Offer("jet", "north", 5000, 960),
    Offer("rail", "north", 2000, 640),
    Offer("bus", "east", 9000, 250),
]


def test_full_box_uses_the_economy_rate():
    parcels = [Parcel(950, 50), Parcel(1000)]
    assert book_freight("north", parcels, OFFERS) == "rail"


def test_largest_supported_load():
    assert book_freight("north", [Parcel(5000)], OFFERS) == "jet"


def test_wrapping_can_bump_the_shipment_up_a_tier():
    assert book_freight("north", [Parcel(2000, 1)], OFFERS) == "jet"


def test_small_parcel_stays_in_zone():
    assert book_freight("north", [Parcel(90)], OFFERS) == "rail"


def test_no_matching_route():
    with pytest.raises(LookupError):
        book_freight("west", [Parcel(12)], OFFERS)


def test_overloaded():
    with pytest.raises(LookupError):
        book_freight("north", [Parcel(5001)], OFFERS)


def test_negative_weight_is_rejected():
    with pytest.raises(ValueError):
        book_freight("east", [Parcel(20, -1)], OFFERS)
