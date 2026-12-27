from collections.abc import Iterable
from dataclasses import dataclass

from quota_account import Account


@dataclass(frozen=True)
class PlanChange:
    account_id: str
    fields: dict[str, int | None]


def sync_limits(
    accounts: dict[str, Account], feed: Iterable[PlanChange]
) -> dict[str, int]:
    remaining = {}
    for event in feed:
        account = accounts.get(event.account_id)
        if account is None:
            continue
        account.apply_plan(event.fields)
        remaining[event.account_id] = account.remaining
    return remaining
