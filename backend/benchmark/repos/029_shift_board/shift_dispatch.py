from crew_roster import ShiftRoster, badge_key


class DispatchBoard:
    def __init__(self, roster: ShiftRoster):
        self._operators = roster.on_duty

    def lookup(self, badge: str) -> str | None:
        return self._operators.get(badge_key(badge))

    def directory(self) -> list[str]:
        rows = sorted(self._operators.items(), key=lambda row: (row[1].casefold(), row[0]))
        return [f"{name} ({badge})" for badge, name in rows]
