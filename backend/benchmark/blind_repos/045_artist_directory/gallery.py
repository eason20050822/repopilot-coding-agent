from dataclasses import dataclass

from portraits import PortraitStore


@dataclass(frozen=True)
class Card:
    artist: str
    portrait: bytes


class Gallery:
    def __init__(self, download):
        self._portraits = PortraitStore(download)

    async def card(self, name):
        display = " ".join(name.split())
        if not display:
            raise ValueError("artist is required")
        image = await self._portraits.get(display.casefold())
        return Card(display, image)
