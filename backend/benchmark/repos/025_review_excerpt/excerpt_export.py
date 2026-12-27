from dataclasses import dataclass

from line_selection import Selection


@dataclass(frozen=True)
class Excerpt:
    source: str
    content: str
    line_count: int


def export_excerpt(name: str, document: str, selection: Selection) -> Excerpt:
    lines = document.splitlines()
    chosen = selection.extract(lines)
    return Excerpt(
        source=name,
        content="\n".join(chosen),
        line_count=len(chosen),
    )


def summary(excerpt: Excerpt) -> str:
    return f"{excerpt.source} ({excerpt.line_count} lines)"
