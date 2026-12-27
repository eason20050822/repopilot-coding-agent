from dataclasses import dataclass, fields
from typing import Mapping


@dataclass(frozen=True)
class DeliveryPolicy:
    retry_count: int
    signature_required: bool
    label_prefix: str

    def __post_init__(self):
        if self.retry_count < 0:
            raise ValueError("retry count cannot be negative")

    def for_route(self, settings: Mapping) -> "DeliveryPolicy":
        options = {}
        for option in fields(self):
            name = option.name
            options[name] = settings.get(name) or getattr(self, name)
        return DeliveryPolicy(**options)
