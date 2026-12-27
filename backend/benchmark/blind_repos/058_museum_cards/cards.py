from dataclasses import dataclass
import re

from fields import read_fields


@dataclass(frozen=True)
class Card:
    accession: str
    title: str
    maker: str
    year: str


def import_card(line: str) -> Card:
    code, separator, data = line.partition("|")
    code = code.strip()
    if not separator or not re.fullmatch(r"[A-Z]{2}-[0-9]{3,6}", code):
        raise ValueError("invalid accession")
    fields = read_fields(data)
    if set(fields) - {"title", "maker", "year"}:
        raise ValueError("unknown catalogue field")
    if not fields.get("title", "").strip():
        raise ValueError("missing title")
    return Card(code, fields["title"], fields.get("maker", "Unknown"), fields.get("year", ""))
