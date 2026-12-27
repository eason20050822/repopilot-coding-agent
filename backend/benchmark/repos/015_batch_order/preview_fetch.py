import asyncio
from collections.abc import Awaitable, Callable

Fetch = Callable[[str], Awaitable[str]]


async def title_for(url: str, fetch: Fetch) -> str:
    try:
        title = await fetch(url)
    except OSError:
        return "(offline)"
    return title.strip() or "(untitled)"


async def load_titles(urls: list[str], fetch: Fetch) -> list[str]:
    jobs = [asyncio.create_task(title_for(url, fetch)) for url in urls]
    return [await job for job in asyncio.as_completed(jobs)]
