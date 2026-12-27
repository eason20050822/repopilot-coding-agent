from dataclasses import dataclass

from preview_fetch import Fetch, load_titles


@dataclass(frozen=True)
class Card:
    url: str
    title: str


class PreviewService:
    def __init__(self, fetch: Fetch):
        self.fetch = fetch

    async def cards(self, links: list[str]) -> list[Card]:
        urls = [link.strip() for link in links if link.strip()]
        if not urls:
            return []
        titles = await load_titles(urls, self.fetch)
        return [Card(url, title) for url, title in zip(urls, titles, strict=True)]
