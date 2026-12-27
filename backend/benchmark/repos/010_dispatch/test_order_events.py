import pytest

from order_desk import OrderDesk


def test_one_time_subscription_cannot_suppress_the_next_listener():
    desk = OrderDesk()
    seen = []

    def first(order):
        seen.append("one:" + order)
        desk.events.unsubscribe(first)

    desk.events.subscribe(first)
    desk.events.subscribe(seen.append)
    desk.confirm("X", 10)
    desk.confirm("Y", 7)
    assert seen == ["one:X", "X", "Y"]


def test_late_subscriber_starts_at_next_purchase():
    desk = OrderDesk()
    seen = []
    desk.events.subscribe(lambda order: desk.events.subscribe(seen.append))
    desk.confirm("first", 11)
    desk.confirm("next", 5)
    assert seen == ["next"]


def test_duplicate_subscription_and_delivery_do_not_double_bill():
    desk = OrderDesk()
    seen = []
    desk.events.subscribe(seen.append)
    desk.events.subscribe(seen.append)
    assert desk.confirm("A", 9)
    assert not desk.confirm("A", 9)
    assert seen == ["A"]
    assert desk.total() == 9


def test_listeners_read_committed_state_in_registration_order():
    desk = OrderDesk()
    seen = []
    desk.events.subscribe(lambda order: seen.append(order))
    desk.events.subscribe(lambda order: seen.append(desk.total()))
    desk.confirm("A", 14)
    assert seen == ["A", 14]


def test_invalid_orders_are_silent():
    desk = OrderDesk()
    seen = []
    desk.events.subscribe(seen.append)
    with pytest.raises(ValueError):
        desk.confirm("B", 0)
    assert not seen
    assert desk.total() == 0
