import asyncio

import pytest

from incident_feed import Incident, IncidentFeed


def recorder(log, name):
    async def record(incident):
        log.append((name, incident))

    return record


def test_team_routing_and_order():
    feed = IncidentFeed()
    log = []
    feed.watch(" Ops ", recorder(log, "pager"))
    feed.watch("billing", recorder(log, "email"))
    feed.watch("ops", recorder(log, "chat"))

    assert asyncio.run(feed.report("OPS", "  High load ")) == 2
    notice = Incident("ops", "High load")
    assert log == [("pager", notice), ("chat", notice)]


def test_unsubscribe_only_removes_that_registration():
    feed = IncidentFeed()
    log = []
    handler = recorder(log, "archive")
    stop = feed.watch("db", handler)
    feed.watch("db", handler)
    stop()
    stop()

    assert asyncio.run(feed.report("db", "Read only")) == 1
    assert log == [("archive", Incident("db", "Read only"))]


def test_empty_incident_cannot_be_sent():
    with pytest.raises(ValueError):
        asyncio.run(IncidentFeed().report("ops", "  "))


def test_one_shot_watcher_does_not_hide_the_next_subscription():
    feed = IncidentFeed()
    log = []

    async def once(incident):
        log.append(("once", incident))
        stop()

    stop = feed.watch("ops", once)
    feed.watch("ops", recorder(log, "audit"))

    async def publish():
        first = await feed.report("ops", "Down")
        second = await feed.report("ops", "Up")
        return first, second

    assert asyncio.run(publish()) == (2, 1)
    assert [name for name, _ in log] == ["once", "audit", "audit"]


def test_watcher_added_during_delivery_starts_on_next_incident():
    feed = IncidentFeed()
    log = []

    async def escalate(incident):
        if incident.summary == "Down":
            feed.watch(incident.team, recorder(log, "backup"))

    feed.watch("ops", escalate)

    async def publish():
        await feed.report("ops", "Down")
        await feed.report("ops", "Recovered")

    asyncio.run(publish())
    assert log == [("backup", Incident("ops", "Recovered"))]
