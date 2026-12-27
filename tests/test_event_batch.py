"""SQLite batching keeps the individual event stream usable by reconnecting clients."""

import sqlite3
from contextlib import contextmanager
from threading import Event as Signal

import pytest

from backend.config import Settings
from backend.graph.types import Event, RunRequest
from backend.service import Control, Service


@pytest.fixture
def service(tmp_path):
    instance = Service(Settings(database=tmp_path / "events.sqlite3"))
    try:
        yield instance
    finally:
        instance.close()


def event(seq, kind="line", message="输出", ms=0, **data):
    return Event(
        seq=seq,
        node="FINAL_REPORT" if kind == "result" else "REPRODUCE_BUG",
        kind=kind,
        attempt=1,
        message=message,
        elapsed_ms=ms,
        data=data,
    )


def work(service, monkeypatch, driver):
    monkeypatch.setattr("backend.service.run_repair", driver)
    service.history.create("run", "日志", "001")
    service._work("run", RunRequest(case_id="001"), Control())
    return service.history.read("run")


def test_burst_commits_fewer_transactions_without_coalescing_sse_ids(service, monkeypatch):
    statements = []
    original = service.history.open

    @contextmanager
    def traced():
        with original() as db:
            db.set_trace_callback(statements.append)
            yield db

    monkeypatch.setattr(service.history, "open", traced)
    lines = [event(i, message=f"日志 {i}") for i in range(1, 1027)]
    final = event(1027, "result", report={"status": "failed", "attempts": []})

    def driver(request, *, emit, **kwargs):
        for line in lines:
            emit(line)
        emit(final)

    status, rows = work(service, monkeypatch, driver)
    # Count actual SQLite commits, including run creation, result and final read.
    assert statements.count("COMMIT") <= 37
    assert status == "failed"
    assert [seq for seq, _ in rows] == list(range(1, 1028))
    assert [Event.model_validate_json(raw) for _, raw in rows] == [*lines, final]
    assert service.history.read("run", after=1024) == (status, rows[1024:])


def test_time_bytes_and_control_events_flush_in_order(service, monkeypatch):
    seen = []

    def driver(request, *, emit, **kwargs):
        for item in [
            event(1),
            event(2, ms=79),
            event(3, ms=80),
            event(4, message="界" * 9000, ms=81),
            event(5, message="界" * 2000, ms=82),
            event(6, ms=83),
            event(7, "info", ms=84, diff="patch"),
            event(8, ms=85),
            event(9, ms=86),
            event(10, "approval", ms=87),
        ]:
            emit(item)
            status, rows = service.history.read("run")
            seen.append((status, rows[-1][0]))

    status, rows = work(service, monkeypatch, driver)
    assert [n for _, n in seen] == [1, 1, 3, 3, 5, 5, 7, 8, 8, 10]
    assert status == "waiting"
    assert [n for n, _ in rows] == list(range(1, 11))
    assert service.history.get("run")["patches"][0]["diff"] == "patch"


def test_worker_exception_flushes_pending_lines_before_result(service, monkeypatch):
    def fail(request, *, emit, **kwargs):
        emit(event(1))
        emit(event(2))
        raise RuntimeError("private message")

    status, rows = work(service, monkeypatch, fail)
    assert status == "error"
    assert [seq for seq, _ in rows] == [1, 2, 3]
    assert [Event.model_validate_json(raw).kind for _, raw in rows] == ["line", "line", "result"]
    assert "private message" not in rows[-1][1]


def test_cancellation_during_log_burst_keeps_the_tail(service, monkeypatch):
    ready, release = Signal(), Signal()

    def driver(request, *, emit, cancelled, **kwargs):
        emit(event(1))
        emit(event(2))
        ready.set()
        assert release.wait(10)
        status = "cancelled" if cancelled() else "failed"
        emit(event(3, "result", report={"status": status, "attempts": []}))

    monkeypatch.setattr("backend.service.run_repair", driver)
    uid = service.submit(RunRequest(case_id="001"))
    try:
        assert ready.wait(10)
        assert len(service.history.read(uid)[1]) == 1
        assert service.cancel(uid)
    finally:
        release.set()
        service.close()
    status, rows = service.history.read(uid, after=1)
    assert status == "cancelled"
    assert [seq for seq, _ in rows] == [2, 3]
    assert Event.model_validate_json(rows[0][1]) == event(2)


def test_duplicate_rolls_back_the_entire_sqlite_batch_and_preserves_audit(service):
    db = service.history
    db.create("run", "日志", "001")
    db.record("run", event(1))
    with pytest.raises(sqlite3.IntegrityError):
        db.record_lines("run", [event(2), event(1)])
    for invalid in (event(3, "approval"), event(3, diff="untracked")):
        with pytest.raises(ValueError):
            db.record_lines("run", [event(2), invalid])
    assert db.read("run", after=1) == ("running", [])
    assert db.get("run")["patches"] == []
