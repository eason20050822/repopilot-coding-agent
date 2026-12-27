from freight import Parcel, book_freight
from tariffs import Offer


def test_only_the_in_zone_offer_covering_both_wrappers_wins():
    parcels = [Parcel(93, 7), Parcel(54, 6)]
    offers = [
        Offer("local", "bay", 159, 20),
        Offer("express", "bay", 300, 80),
        Offer("ferry", "bay", 160, 50),
        Offer("truck", "hills", 160, 10),
    ]
    assert book_freight("bay", parcels, offers) == "ferry"
