import asyncio

from observations import Observation, encode_batch


class Outbox:
    def __init__(self, upload, size=20):
        if size < 1:
            raise ValueError("batch size must be positive")
        self._upload = upload
        self._size = size
        self._waiting = []
        self._lock = asyncio.Lock()

    def add(self, site, count):
        self._waiting.append(Observation(site, count))

    def pending(self):
        return encode_batch(self._waiting)

    async def flush(self):
        async with self._lock:
            entries, self._waiting = self._waiting, []
            sent = 0
            try:
                while sent < len(entries):
                    batch = entries[sent:sent + self._size]
                    await self._upload(encode_batch(batch))
                    sent += len(batch)
            except (Exception, asyncio.CancelledError):
                self._waiting = entries[sent:]
                raise
            return sent
