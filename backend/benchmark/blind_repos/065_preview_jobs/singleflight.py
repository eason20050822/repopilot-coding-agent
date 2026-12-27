import asyncio


class SharedJobs:
    def __init__(self):
        self._active = {}

    def _finished(self, key, task):
        if self._active.get(key) is task:
            del self._active[key]
        if not task.cancelled():
            task.exception()

    async def run(self, key, factory):
        task = self._active.get(key)
        if task is None or task.done():
            task = asyncio.create_task(factory())
            self._active[key] = task
            task.add_done_callback(lambda done: self._finished(key, done))
        return await task
