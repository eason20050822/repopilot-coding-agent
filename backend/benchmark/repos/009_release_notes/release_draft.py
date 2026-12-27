from dataclasses import dataclass, field


@dataclass
class Draft:
    sections: dict[str, list[str]] = field(default_factory=dict)

    def add(self, section: str, line: str) -> None:
        if not section.strip() or not line.strip():
            raise ValueError("missing heading or text")
        self.sections.setdefault(section.strip(), []).append(line.strip())

    def remove_section(self, section: str) -> None:
        self.sections.pop(section, None)

    def publish_to(self, archive, tag: str) -> None:
        if not self.sections:
            raise ValueError("empty release")
        archive.publish(tag, self.sections)
