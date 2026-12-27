from dataclasses import dataclass, field


@dataclass
class Channel:
    gain: int = 0
    sends: dict[str, int] = field(default_factory=dict)


@dataclass
class Mix:
    channels: dict[str, Channel] = field(default_factory=dict)

    def add(self, name: str) -> None:
        if not name or name in self.channels:
            raise ValueError("invalid channel name")
        self.channels[name] = Channel()

    def set_gain(self, name: str, db: int) -> None:
        if not -60 <= db <= 12:
            raise ValueError("gain outside range")
        self.channels[name].gain = db

    def set_send(self, name: str, bus: str, percent: int) -> None:
        if not 0 <= percent <= 100:
            raise ValueError("send outside range")
        self.channels[name].sends[bus] = percent
