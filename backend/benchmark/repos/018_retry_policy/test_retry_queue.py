import pytest

from retry_queue import schedule_retries


@pytest.mark.parametrize("payload", ['{"retries": true}', '{"retries": false}', '{"start_delay": true}'])
def test_boolean_settings_rejected(payload):
    with pytest.raises(ValueError):
        schedule_retries(payload, 100)


def test_zero_disables_retries():
    assert schedule_retries('{"retries": 0}', 100) == []


def test_delay_is_capped():
    assert schedule_retries('{"start_delay": 50}', 120) == [170, 230, 290]


def test_default_backoff():
    assert schedule_retries("{}", 100) == [101, 103, 107]


@pytest.mark.parametrize("payload", ['{"retries": 1.0}', '{"retries": "2"}', '{"retries": 9}'])
def test_other_invalid_counts(payload):
    with pytest.raises(ValueError):
        schedule_retries(payload, 100)
