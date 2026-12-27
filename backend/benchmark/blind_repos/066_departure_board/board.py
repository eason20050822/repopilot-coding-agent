from timetable import code, schedule


class DepartureBoard:
    def __init__(self, fetch):
        self.fetch = fetch
        self._cache = {}

    def clear_station(self, station):
        station = code(station)
        for key in list(self._cache):
            if key[0] == station:
                del self._cache[key]

    async def departures(self, station, line):
        key = (code(station), code(line))
        if key in self._cache:
            return self._cache[key]
        rows = await self.fetch(*key)
        result = schedule(rows)
        self._cache[key] = result
        return result
