from ticket_board import TicketBoard


def test_nested_delivery_preserves_token_identity_and_rechecks_outer_turn():
    board = TicketBoard({"a": "x", "b": "x"})
    seen = []

    def head(event):
        if event.ticket == "a":
            remove_second()
            board.watch(tail)
            board.move("b", "y")

    def tail(event):
        seen.append(event.ticket)

    board.watch(head)
    board.watch(tail)
    remove_second = board.watch(tail)
    board.move("a", "y")
    assert seen == ["b", "b", "a"]
