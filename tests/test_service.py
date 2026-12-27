"""Durable state, worker shutdown and failure boundaries independent of ASGI."""

from __future__ import annotations

import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from backend.config import Settings
from backend.graph.types import Event, RunRequest
from backend.history import History
from backend.service import Busy, Service


@pytest.fixture
def settings(tmp_path):
    return Settings(database=tmp_path / "audit.sqlite3")


def event(seq: int, *, kind="info", attempt=1, **data):
    return Event(
        seq=seq,
        node="HITL_APPROVAL" if kind == "approval" else "GENERATE_DIFF",
        kind=kind,
        message="审查补丁",
        attempt=attempt,
        data=data,
        elapsed_ms=seq,
    )


def wait_for(history, uid, status):
    deadline = time.monotonic() + 20
    while True:
        row = history.get(uid)
        if row["status"] == status:
            return row
        assert row["status"] in {"running", "waiting"} and time.monotonic() < deadline, row
        time.sleep(0.025)


def test_timeout_declines_patch_and_late_decision_is_ignored(settings):
    service = Service(settings, approval_timeout=0.05)
    try:
        uid = service.submit(RunRequest(case_id="001", runner="python", hitl=True))
        row = wait_for(service.history, uid, "rejected")
        assert not service.respond(uid, 1, True)
        assert row["patches"][0]["decision"] == "timeout"
        assert row["patches"][0]["outcome"] == "not_applied"
        assert not row["report"]["attempts"][0]["applied"]
        status, events = service.history.read(uid)
        assert status == "rejected"
        assert not any(json.loads(payload)["node"] == "APPLY_AND_VERIFY" for _, payload in events)
    finally:
        service.close()


def test_service_close_wakes_waiters_and_releases_capacity(settings):
    service = Service(settings, capacity=1)
    try:
        request = RunRequest(case_id="001", runner="python", hitl=True)
        uid = service.submit(request)
        wait_for(service.history, uid, "waiting")
        with pytest.raises(Busy):
            service.submit(request)
        assert len(service.history.recent()) == 1
    finally:
        service.close()
    assert not service.active
    row = History(settings.database).get(uid)
    assert row["status"] == "cancelled"
    assert row["patches"][0]["decision"] == "cancelled"
    assert row["patches"][0]["outcome"] == "not_applied"
    with pytest.raises(Busy):
        service.submit(request)
    assert len(service.history.recent()) == 1
    assert not service.active


def test_only_one_concurrent_approval_can_win(settings):
    service = Service(settings)
    try:
        uid = service.submit(RunRequest(case_id="001", version="v2", runner="python", hitl=True))
        wait_for(service.history, uid, "waiting")
        gate = Barrier(2, timeout=5)

        def reply(accept):
            gate.wait()
            return service.respond(uid, 1, accept)

        with ThreadPoolExecutor(max_workers=2) as pool:
            answers = list(pool.map(reply, (True, False)))
        assert sum(answers) == 1
        approved = answers[0]
        row = wait_for(service.history, uid, "passed" if approved else "rejected")
        assert row["patches"][0]["decision"] == ("approved" if approved else "rejected")
        assert row["report"]["attempts"][0]["applied"] is approved
    finally:
        service.close()


def test_worker_error_records_terminal_event_without_exception_text(settings, monkeypatch, caplog):
    private = "synthetic-credential-canary"

    def fail(request, *, emit, **kwargs):
        emit(event(1))
        raise RuntimeError("private endpoint response " + private)

    monkeypatch.setattr("backend.service.run_repair", fail)
    service = Service(settings)
    try:
        uid = service.submit(RunRequest(case_id="001"))
        row = wait_for(service.history, uid, "error")
    finally:
        service.close()
    status, transcript = service.history.read(uid)
    assert status == "error"
    assert [seq for seq, _ in transcript] == [1, 2]
    final = Event.model_validate_json(transcript[-1][1])
    assert final.kind == "result" and final.node == "FINAL_REPORT"
    assert final.data["report"] == row["report"]
    assert private not in json.dumps([row, transcript]) + caplog.text


def test_recovery_marks_interrupted_runs_and_preserves_event_history(settings):
    history = History(settings.database)
    for uid in ("still-running", "pending-approval", "closed"):
        history.create(uid, "测试", "001")
        history.record(uid, event(1, diff="diff for " + uid))
    history.record("pending-approval", event(2, kind="approval"))
    history.record("closed", event(2, kind="result", report={"status": "failed", "attempts": []}))
    before = history.get("closed")
    assert history.get("pending-approval")["status"] == "waiting"

    restarted = Service(settings)
    try:
        for uid in ("still-running", "pending-approval"):
            assert restarted.history.get(uid)["status"] == "error"
            assert not restarted.respond(uid, 1, True)
            assert not restarted.cancel(uid)
        assert restarted.history.get("closed") == before
        _, events = restarted.history.read("pending-approval", after=1)
        assert len(events) == 1 and json.loads(events[0][1])["kind"] == "approval"
        assert restarted.history.get("pending-approval")["patches"][0]["diff"] == (
            "diff for pending-approval"
        )
    finally:
        restarted.close()


@pytest.mark.parametrize("terminal", ["restart", "error"])
def test_interrupted_verification_never_claims_a_pass_or_rollback(settings, terminal):
    history = History(settings.database)
    for decision in ("approved", "auto", "rejected", "timeout", "cancelled", None):
        uid = str(decision)
        history.create(uid, "测试", "001")
        history.record(uid, event(1, diff="proposed change"))
        if decision is not None:
            history.decision(uid, 1, decision)
        if terminal == "error":
            history.record(uid, event(2, kind="result", report={"status": "error", "attempts": []}))
    for _ in range(2):
        history.recover()
        for decision in ("approved", "auto", "rejected", "timeout", "cancelled", None):
            row = history.get(str(decision))
            assert row["status"] == "error"
            patch = row["patches"][0]
            assert patch["decision"] == (decision or "interrupted")
            expected = "interrupted" if decision in ("approved", "auto") else "not_applied"
            assert patch["outcome"] == expected


def test_duplicate_patch_cannot_partially_commit_event_or_modify_audit(settings):
    history = History(settings.database)
    history.create("one", "测试", "001")
    history.record("one", event(1, diff="original"))
    history.decision("one", 1, "approved")
    before = history.get("one")
    with pytest.raises(sqlite3.IntegrityError):
        history.record("one", event(2, diff="same attempt, different patch"))
    with pytest.raises(sqlite3.IntegrityError):
        history.record("one", event(1, kind="approval"))
    assert history.get("one") == before
    assert history.read("one", after=1) == ("running", [])
    with pytest.raises(KeyError):
        history.read("absent")
    with pytest.raises(sqlite3.IntegrityError):
        history.record("absent", event(1))
