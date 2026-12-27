import pytest

from quota_account import Account
from quota_feed import PlanChange, sync_limits


def test_suspension_stops_the_next_submission():
    account = Account(20, used=3)
    report = sync_limits({"a": account}, [PlanChange("a", {"daily_limit": 0})])
    assert report == {"a": 0}
    assert not account.submit()
    assert account.used == 3


@pytest.mark.parametrize("changes", [{}, {"daily_limit": None}])
def test_incomplete_change_keeps_the_limit(changes):
    account = Account(8, used=2)
    assert sync_limits({"a": account}, [PlanChange("a", changes)]) == {"a": 6}
    assert account.daily_limit == 8


def test_upgrade_keeps_usage_and_ignores_unknown_accounts():
    accounts = {"a": Account(3, used=2), "b": Account(4)}
    feed = [PlanChange(name, {"daily_limit": 10}) for name in ("x", "a")]
    assert sync_limits(accounts, feed) == {"a": 8}
    assert accounts["b"].daily_limit == 4


def test_invalid_quota_does_not_change_state():
    account = Account(8)
    with pytest.raises(ValueError):
        sync_limits({"a": account}, [PlanChange("a", {"daily_limit": -1})])
    assert account.daily_limit == 8
