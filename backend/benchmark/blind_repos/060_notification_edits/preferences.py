from dataclasses import dataclass


@dataclass(frozen=True)
class Digest:
    enabled: bool = True
    hour: int = 9
    language: str = "en"

    def __post_init__(self):
        if type(self.hour) is not int or not 0 <= self.hour <= 23:
            raise ValueError("invalid local hour")
        if type(self.enabled) is not bool or not self.language:
            raise ValueError("invalid digest settings")


@dataclass(frozen=True)
class Preferences:
    email: bool = True
    footer: str | None = None
    digest: Digest = Digest()

    def __post_init__(self):
        if type(self.email) is not bool:
            raise ValueError("invalid email switch")
        if self.footer is not None and not isinstance(self.footer, str):
            raise ValueError("invalid footer")

    @classmethod
    def load(cls, fields: dict) -> "Preferences":
        data = dict(fields)
        schedule = Digest(**data.pop("digest", {}))
        return cls(digest=schedule, **data)
