"""Exercise the cancellation boundary with real sandbox pytest runs, without sleeps."""

from __future__ import annotations

from threading import Event

import pytest

from backend.config import Settings
from backend.graph.types import RunRequest
from backend.sandbox import Workspace
from backend.sandbox.patch import Receipt
from backend.service import Service


@pytest.mark.parametrize("runner", ["python", "langgraph"])
def test_cancel_during_final_verification_rolls_back(tmp_path, monkeypatch, runner):
    verifying, release = Event(), Event()
    real_run, real_rollback = Workspace.run_pytest, Receipt.rollback
    snapshots = []
    rollback_checks = []

    def gate(workspace, *args, **kwargs):
        snapshots.append({p: p.read_bytes() for p in workspace.root.rglob("*.py")})
        if len(snapshots) == 2:
            verifying.set()
            assert release.wait(15)
        return real_run(workspace, *args, **kwargs)

    def audit_rollback(receipt):
        real_rollback(receipt)
        rollback_checks.append(all(p.read_bytes() == data for p, data in snapshots[0].items()))

    monkeypatch.setattr(Workspace, "run_pytest", gate)
    monkeypatch.setattr(Receipt, "rollback", audit_rollback)
    service = Service(Settings(database=tmp_path / "history.db"))
    try:
        uid = service.submit(RunRequest(case_id="001", version="v2", runner=runner))
        assert verifying.wait(15)
        assert service.cancel(uid)
        assert not service.cancel(uid)
    finally:
        release.set()
        service.close()
    record = service.history.get(uid)
    assert len(snapshots) == 2 and snapshots[0] != snapshots[1]
    assert rollback_checks == [True]
    assert record["status"] == "cancelled"
    assert record["report"]["diff"] == ""
    attempt = record["report"]["attempts"][-1]
    assert not attempt["passed"] and attempt["rolled_back"] and attempt["applied"]
    assert record["patches"][-1]["outcome"] == "rolled_back"


def test_cancel_is_refused_after_result_even_before_worker_returns(tmp_path, monkeypatch):
    import backend.service as module

    original = module.run_repair
    ready, release = Event(), Event()

    def pause_after_history(*args, **kwargs):
        result = original(*args, **kwargs)
        ready.set()
        assert release.wait(15)
        return result

    monkeypatch.setattr(module, "run_repair", pause_after_history)
    service = Service(Settings(database=tmp_path / "history.db"))
    try:
        uid = service.submit(RunRequest(case_id="001", runner="python"))
        assert ready.wait(15)
        assert service.history.get(uid)["status"] == "passed"
        assert not service.cancel(uid)
    finally:
        release.set()
        service.close()
    assert service.history.get(uid)["report"]["diff"]
