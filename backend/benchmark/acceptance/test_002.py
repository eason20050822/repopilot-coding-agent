from backfill import PageJob, backfill_plan


def test_one_row_survives_after_two_very_large_pages():
    cursor = 37
    size = 2**55 + 3
    end = cursor + 2 * size + 1
    assert list(backfill_plan("events", cursor, end, size)) == [
        PageJob("events", cursor, size),
        PageJob("events", cursor + size, size),
        PageJob("events", end - 1, 1),
    ]
