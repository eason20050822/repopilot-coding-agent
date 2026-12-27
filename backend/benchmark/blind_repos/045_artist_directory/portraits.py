import asyncio


class PortraitStore:
    def __init__(self, download):
        self._download = download
        self._ready = {}
        self._pending = {}

    def _settle(self, key, task):
        self._pending.pop(key, None)
        if not task.cancelled() and task.exception() is None:
            self._ready[key] = task.result()

    async def get(self, key):
        if key in self._ready:
            return self._ready[key]
        if key not in self._pending:
            task = asyncio.create_task(self._download(key))
            self._pending[key] = task
            task.add_done_callback(lambda done: self._settle(key, done))
        return await self._pending[key]
