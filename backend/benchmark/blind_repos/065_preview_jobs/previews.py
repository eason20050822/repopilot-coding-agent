from dataclasses import dataclass

from singleflight import SharedJobs


@dataclass(frozen=True)
class Cut:
    track: str
    start_ms: int
    end_ms: int

    def __post_init__(self):
        if not self.track or self.start_ms < 0 or self.end_ms <= self.start_ms:
            raise ValueError("invalid preview range")


class PreviewDesk:
    def __init__(self, render):
        self.render = render
        self.jobs = SharedJobs()

    async def preview(self, cut: Cut, codec="aac"):
        codec = codec.strip().lower()
        if codec not in {"aac", "opus"}:
            raise ValueError("unsupported codec")
        return await self.jobs.run((cut, codec), lambda: self.render(cut, codec))
