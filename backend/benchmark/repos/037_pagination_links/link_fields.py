import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Link:
    target: str
    parameters: dict[str, str]


def _parts(value: str, separator: str) -> list[str]:
    return [field.strip() for field in value.split(separator)]


def _parameter(field: str) -> tuple[str, str]:
    key, equals, raw = field.partition("=")
    if not equals or not key.strip():
        raise ValueError("missing link parameter")
    value = raw.strip()
    if value.startswith('"'):
        if len(value) < 2 or not value.endswith('"'):
            raise ValueError("unterminated quoted parameter")
        value = re.sub(r"\\(.)", r"\1", value[1:-1])
    return key.strip().lower(), value


def parse_links(header: str) -> list[Link]:
    if not header.strip():
        return []
    links = []
    for entry in _parts(header, ","):
        target, *fields = _parts(entry, ";")
        if not target.startswith("<") or not target.endswith(">"):
            raise ValueError("expected a link target in angle brackets")
        attributes = dict(_parameter(field) for field in fields)
        links.append(Link(target[1:-1], attributes))
    return links
