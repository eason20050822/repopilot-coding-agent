from dataclasses import dataclass


@dataclass(frozen=True)
class Image:
    repository: str
    tag: str

    def label(self) -> str:
        return f"{self.repository}@{self.tag}"


def parse_release(line: str) -> tuple[str, Image]:
    team, reference = line.strip().split(":", 1)
    repository, tag = reference.split(":", 1)
    if not team or not repository or not tag:
        raise ValueError("Incomplete release line")
    return team, Image(repository, tag)
