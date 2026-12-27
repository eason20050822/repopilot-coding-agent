from dataclasses import dataclass
from typing import Mapping

from courier_rules import DeliveryPolicy


@dataclass(frozen=True)
class DispatchJob:
    label: str
    max_attempts: int
    signature_required: bool


def build_dispatch_job(
    parcel_id: str, account: DeliveryPolicy, route: Mapping
) -> DispatchJob:
    code = parcel_id.strip().upper()
    if not code:
        raise ValueError("parcel id is required")
    policy = account.for_route(route)
    return DispatchJob(
        label=policy.label_prefix + code,
        max_attempts=1 + policy.retry_count,
        signature_required=policy.signature_required,
    )
