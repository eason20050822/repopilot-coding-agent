from dataclasses import asdict

from preferences import Preferences


class NotificationSettings:
    def __init__(self):
        self._current = Preferences()

    def export(self) -> dict:
        return asdict(self._current)

    def import_profile(self, fields: dict) -> None:
        self._current = Preferences.load(fields)

    def edit(self, changes: dict) -> None:
        fields = self.export()
        fields.update({key: value for key, value in changes.items() if value})
        self._current = Preferences.load(fields)
