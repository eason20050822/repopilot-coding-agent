import asyncio

from incident_feed import IncidentFeed


def test_reentrant_report_has_its_own_snapshot():
    feed, seen = IncidentFeed(), []

    async def collect(event):
        seen.append(("tail", event.summary))

    async def first(event):
        seen.append(("head", event.summary))
        if event.summary == "outer":
            cancel()
            feed.watch("ops", collect)
            assert await feed.report("OPS", "inner") == 2

    cancel = feed.watch("ops", first)
    feed.watch("ops", collect)
    assert asyncio.run(feed.report("ops", "outer")) == 2
    assert seen == [("head", "outer"), ("tail", "inner"), ("tail", "inner"), ("tail", "outer")]
