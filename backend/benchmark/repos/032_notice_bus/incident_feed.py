from dataclasses import dataclass

from notice_bus import NoticeBus


@dataclass(frozen=True)
class Incident:
    team: str
    summary: str


class IncidentFeed:
    def __init__(self):
        self._bus = NoticeBus[Incident]()

    def watch(self, team: str, handler):
        return self._bus.subscribe(team.strip().casefold(), handler)

    async def report(self, team: str, summary: str) -> int:
        incident = Incident(team.strip().casefold(), summary.strip())
        if not incident.team or not incident.summary:
            raise ValueError("Team and summary are required")
        return await self._bus.send(incident.team, incident)
