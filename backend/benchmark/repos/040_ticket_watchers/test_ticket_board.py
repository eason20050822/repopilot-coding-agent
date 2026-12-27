from ticket_board import StatusChange, TicketBoard


def test_first_watcher_can_cancel_a_pending_notification():
    board = TicketBoard({"T1": "open"})
    calls = []

    def archive(change):
        calls.append("archive")
        cancel_reminder()

    board.watch(archive)
    cancel_reminder = board.watch(lambda change: calls.append("reminder"))
    board.watch(lambda change: calls.append("audit"))
    board.move("T1", "closed")
    assert calls == ["archive", "audit"]


def test_resubscribing_the_same_watcher_starts_with_the_next_change():
    board = TicketBoard({"T1": "open"})
    seen = []
    notify = seen.append

    def restart(change):
        if change.after == "review":
            cancel()
            board.watch(notify)

    board.watch(restart)
    cancel = board.watch(notify)
    board.move("T1", "review")
    board.move("T1", "closed")
    assert seen == [StatusChange("T1", "review", "closed")]


def test_cancelling_one_of_two_matching_subscriptions_during_delivery():
    board = TicketBoard({"T1": "open"})
    seen = []
    notify = seen.append
    board.watch(lambda change: cancel_second())
    board.watch(notify)
    cancel_second = board.watch(notify)
    board.move("T1", "closed")
    assert seen == [StatusChange("T1", "open", "closed")]


def test_two_live_subscriptions_to_the_same_callback_keep_their_positions():
    board = TicketBoard({"T1": "open"})
    calls = []

    def notify(change):
        calls.append("notify")

    board.watch(notify)
    board.watch(lambda change: calls.append("audit"))
    board.watch(notify)
    board.move("T1", "closed")
    assert calls == ["notify", "audit", "notify"]


def test_new_watcher_can_see_a_nested_change_but_not_the_current_one():
    board = TicketBoard({"parent": "open", "child": "open"})
    seen = []

    def cascade(change):
        if change.ticket == "parent":
            board.watch(seen.append)
            board.move("child", "closed")

    board.watch(cascade)
    board.move("parent", "closed")
    assert seen == [StatusChange("child", "open", "closed")]


def test_self_cancellation_does_not_skip_the_next_watcher():
    board = TicketBoard({"T1": "open"})
    calls = []

    def once(change):
        calls.append("once")
        cancel()

    cancel = board.watch(once)
    board.watch(lambda change: calls.append(change.after))
    board.move("T1", "review")
    board.move("T1", "closed")
    assert calls == ["once", "review", "closed"]


def test_cancellation_is_idempotent():
    board = TicketBoard({"T1": "open"})
    seen = []
    cancel = board.watch(seen.append)
    cancel()
    cancel()
    board.move("T1", "closed")
    assert seen == []


def test_repeating_the_current_state_is_silent():
    board = TicketBoard({"T1": "open"})
    seen = []
    board.watch(seen.append)
    board.move("T1", "open")
    assert seen == []
