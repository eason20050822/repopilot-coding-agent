import pytest
from retry_queue import schedule_retries


def test_disabled_retries_still_validate_delay():
    with pytest.raises(ValueError):
        schedule_retries('{"retries": 0, "start_delay": true}', 10)


def test_both_integer_upper_limits_are_inclusive():
    assert schedule_retries('{"retries": 8, "start_delay": 60}', 10) == [
        70,
        130,
        190,
        250,
        310,
        370,
        430,
        490,
    ]
