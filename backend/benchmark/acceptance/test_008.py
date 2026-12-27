from shift_queue import ShiftQueue


def test_monitors_from_three_shifts_agree_after_completion():
    queue = ShiftQueue()
    first = queue.monitor()
    queue.enqueue("inbound")
    assert queue.reset_queue() == 1
    second = queue.monitor()
    queue.enqueue("scan")
    assert queue.reset_queue() == 1
    third = queue.monitor()
    assert first.preview() == second.preview() == third.preview() == ()
    queue.enqueue("pack")
    queue.enqueue("ship")
    assert queue.complete() == "pack"
    assert first.preview() == second.preview() == third.preview() == ("ship",)
