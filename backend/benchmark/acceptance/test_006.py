from quota_account import Account
from quota_feed import PlanChange, sync_limits


def test_incomplete_updates_keep_suspension_until_explicit_reactivation():
    account = Account(12, used=4)
    accounts = {"team": account}
    changes = [
        PlanChange("team", {"daily_limit": 0}),
        PlanChange("team", {}),
        PlanChange("team", {"daily_limit": None}),
    ]
    assert sync_limits(accounts, changes) == {"team": 0}
    assert not account.submit()
    assert sync_limits(accounts, [PlanChange("team", {"daily_limit": 5})]) == {"team": 1}
    assert account.submit()
    assert not account.submit()
