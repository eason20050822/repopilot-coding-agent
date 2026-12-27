import copy


class ReleaseArchive:
    def __init__(self):
        self._versions: dict[str, dict[str, list[str]]] = {}

    def publish(self, tag: str, sections: dict[str, list[str]]) -> None:
        if tag in self._versions:
            raise ValueError("duplicate release")
        self._versions[tag] = copy.copy(sections)

    def render(self, tag: str) -> str:
        lines = []
        for heading, notes in self._versions[tag].items():
            lines.append(f"## {heading}")
            lines.extend(f"- {note}" for note in notes)
        return "\n".join(lines)

    def tags(self) -> tuple[str, ...]:
        return tuple(self._versions)
