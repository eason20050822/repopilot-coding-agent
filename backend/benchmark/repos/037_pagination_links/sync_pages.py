from dataclasses import dataclass
from urllib.parse import urljoin

from link_fields import parse_links


@dataclass(frozen=True)
class PageLinks:
    previous: str | None
    following: str | None
    last: str | None


def page_links(current_url: str, header: str) -> PageLinks:
    destinations = {}
    for link in parse_links(header):
        relations = link.parameters.get("rel", "").lower().split()
        for relation in relations:
            destinations.setdefault(relation, urljoin(current_url, link.target))
    return PageLinks(
        previous=destinations.get("prev"),
        following=destinations.get("next"),
        last=destinations.get("last"),
    )
