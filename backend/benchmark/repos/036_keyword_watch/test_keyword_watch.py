import pytest

from keyword_watch import KeywordWatch
from ticket_digest import Ticket, pending_alerts


def test_alerts_skip_closed_tickets_and_merge_repeated_mentions():
    tickets = [
        Ticket(14, "Cache outage", "retry CACHE after deploy"),
        Ticket(15, "cache disabled", closed=True),
        Ticket(16, "slow response"),
    ]
    assert pending_alerts(tickets, [" cache ", "deploy"]) == {14: ["Cache", "deploy"]}


def test_word_boundaries_exclude_embedded_hits():
    assert KeywordWatch(["api"]).mentions("rapid api_key api2") == []


def test_longest_phrase_wins_at_same_position():
    watch = KeywordWatch(["disk", "disk full"])
    assert watch.mentions("Disk Full on disk 3") == ["Disk Full", "disk"]


def test_empty_subscriptions_are_invalid():
    with pytest.raises(ValueError):
        KeywordWatch([" ", ""])


def test_dot_is_part_of_component_name():
    tickets = [Ticket(1, "workerXv2 failed"), Ticket(2, "WORKER.v2 is slow")]
    assert pending_alerts(tickets, ["worker.v2"]) == {2: ["WORKER.v2"]}


def test_bracketed_team_marker_includes_brackets():
    assert KeywordWatch(["[ops]"]).mentions("[OPS] escalation") == ["[OPS]"]


def test_unpaired_punctuation_can_be_subscribed_to():
    watch = KeywordWatch(["retry(", "timeout"])
    assert watch.mentions("retry( timeout") == ["retry(", "timeout"]


def test_pipe_does_not_create_independent_subscriptions():
    watch = KeywordWatch(["red|blue", "red"])
    assert watch.mentions("red|blue, then blue") == ["red|blue"]
