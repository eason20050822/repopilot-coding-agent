import pytest

from backfill import PageJob, backfill_plan
from page_window import Window


def test_resume_from_saved_cursor():
    assert list(backfill_plan("sales", 8, 16, 3)) == [
        PageJob("sales", 8, 3),
        PageJob("sales", 11, 3),
        PageJob("sales", 14, 2),
    ]


def test_snapshot_fits_in_one_page():
    assert list(backfill_plan("ledgers", 0, 2, 50)) == [PageJob("ledgers", 0, 2)]


def test_full_pages_do_not_generate_an_empty_job():
    assert list(backfill_plan("a", 9, 17, 4)) == [PageJob("a", 9, 4), PageJob("a", 13, 4)]


def test_already_complete():
    assert list(backfill_plan("a", 17, 17, 4)) == []


def test_count_preserves_integer_precision():
    assert Window(0, 10**22 + 1, 100).page_count() == 10**20 + 1


def test_out_of_bounds_cursor():
    with pytest.raises(ValueError):
        list(backfill_plan("a", 40, 20, 5))


def test_zero_page_size():
    with pytest.raises(ValueError):
        list(backfill_plan("a", 0, 2, 0))
