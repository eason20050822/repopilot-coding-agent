from collections.abc import Iterable, Mapping
from types import MappingProxyType


def badge_key(badge: str) -> str:
    key = badge.strip().upper()
    if not key:
        raise ValueError("missing badge number")
    return key


class ShiftRoster:
    def __init__(self):
        self._staff: dict[str, str] = {}

    @property
    def on_duty(self) -> Mapping[str, str]:
        return MappingProxyType(self._staff)

    def check_in(self, badge: str, name: str) -> None:
        key = badge_key(badge)
        if key in self._staff or not name.strip():
            raise ValueError("badge in use or missing operator")
        self._staff[key] = name.strip()

    def replace_shift(self, entries: Iterable[tuple[str, str]]) -> None:
        incoming = ShiftRoster()
        for badge, name in entries:
            incoming.check_in(badge, name)
        self._staff = incoming._staff
