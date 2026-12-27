from order_desk import OrderDesk


def test_replacing_a_pending_listener_takes_effect_on_the_next_order():
    desk = OrderDesk()
    seen = []

    def original(order):
        seen.append(("original", order))

    def replacement(order):
        seen.append(("replacement", order))

    def switch(order):
        if order == "A":
            desk.events.unsubscribe(original)
            desk.events.subscribe(replacement)

    desk.events.subscribe(switch)
    desk.events.subscribe(original)
    desk.events.subscribe(lambda order: seen.append(("last", order)))
    desk.confirm("A", 5)
    desk.confirm("B", 9)
    assert seen == [
        ("original", "A"),
        ("last", "A"),
        ("last", "B"),
        ("replacement", "B"),
    ]
