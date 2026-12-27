import pytest

from estimate import capacity, strips_required
from stock import Label, Strip


def test_quote_for_short_run():
    assert strips_required(6, Strip(104), Label(32, 4)) == 2


def test_stock_just_below_cutoff():
    assert capacity(Strip(103), Label(32, 4)) == 2


def test_reserve_both_ends():
    assert capacity(Strip(131, 18, 13), Label(30, 5)) == 3


def test_continuous_stock():
    assert strips_required(7, Strip(90), Label(30, 0)) == 3


def test_no_fit():
    with pytest.raises(ValueError, match="does not fit"):
        strips_required(1, Strip(30, trailer=2), Label(29, 3))


def test_empty_job_uses_no_stock():
    assert strips_required(0, Strip(0), Label(45, 2)) == 0
