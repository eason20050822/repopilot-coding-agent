import pytest

from shift_queue import ShiftQueue


def test_open_monitor_observes_reset():
    queue = ShiftQueue()
    queue.enqueue("invoice")
    first = queue.monitor()
    assert queue.reset_queue() == 1
    assert first.pending() == 0
    assert first.next_job() is None


def test_all_monitors_track_the_new_shift_even_after_empty_reset():
    queue = ShiftQueue()
    first = queue.monitor()
    queue.reset_queue()
    second = queue.monitor()
    queue.enqueue("report")
    assert first.preview() == second.preview() == ("report",)


def test_completion_updates_monitors_in_order():
    queue = ShiftQueue()
    monitor = queue.monitor()
    queue.enqueue(" clean ")
    queue.enqueue("sort")
    assert monitor.preview(1) == ("clean",)
    assert queue.complete() == "clean"
    assert monitor.next_job() == "sort"


def test_reset_advances_only_one_warehouse():
    left, right = ShiftQueue(), ShiftQueue()
    right.enqueue("pack")
    assert left.reset_queue() == 0
    assert (left.shift, right.shift) == (2, 1)
    assert right.monitor().pending() == 1


def test_preview_does_not_accept_negative_lengths():
    queue = ShiftQueue()
    with pytest.raises(ValueError):
        queue.monitor().preview(-1)
