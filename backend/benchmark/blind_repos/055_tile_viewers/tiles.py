from flights import Flights


class MapTiles:
    def __init__(self, renderer):
        self._renderer = renderer
        self._flights = Flights()

    async def fetch(self, zoom: int, x: int, y: int, theme: str = "road") -> bytes:
        if not 0 <= zoom <= 22:
            raise ValueError("invalid zoom")
        extent = 1 << zoom
        if not (0 <= x < extent and 0 <= y < extent):
            raise ValueError("outside map")
        key = (zoom, x, y, theme)
        return await self._flights.run(key, lambda: self._renderer(*key))
