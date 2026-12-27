import pytest
from adjustments import seconds
from results import Result


def test_padded_credits_and_subminute_adjustments_in_series():
    assert seconds("  -000:59  ") == -59
    assert seconds("-00:00") == 0
    assert Result("44", 59, ("-0:01", "-00:58")).adjusted == 0
    with pytest.raises(ValueError):
        _ = Result("44", 58, ("-00:59",)).adjusted
