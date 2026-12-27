"""Crash between two reviews, then reopen the real SQLite audit in another process."""

import os
import subprocess
import sys
import time
from pathlib import Path

from backend.config import Settings
from backend.graph.types import Event, RunRequest
from backend.history import History
from backend.service import Service


def _wait(service, uid, status, *, reviews=0):
    deadline = time.monotonic() + 20
    while True:
        row = service.history.get(uid)
        if row["status"] == status and len(row["patches"]) >= reviews:
            return row
        assert row["status"] in {"running", "waiting"} and time.monotonic() < deadline, row
        time.sleep(0.025)


def _crash_during_review(database: Path) -> None:
    service = Service(Settings(database=database), approval_timeout=30)
    try:
        uid = service.submit(RunRequest(case_id="021", version="v1", hitl=True))
        _wait(service, uid, "waiting", reviews=1)
        assert service.respond(uid, 1, True)
        _wait(service, uid, "waiting", reviews=2)
        # This process owns the service. At this point its pytest subprocess has
        # returned. Bypass normal cancellation and the worker's final report.
        os._exit(0)
    finally:
        service.close()


def test_restart_after_real_rollback_and_interrupted_review(tmp_path):
    database = tmp_path / "audit.sqlite3"
    script = Path(__file__).resolve()
    env = {**os.environ, "PYTHONPATH": str(script.parents[1])}
    env.update(dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(tmp_path)))
    subprocess.run(
        [sys.executable, "-B", "-X", "utf8", str(script), str(database)],
        env=env,
        cwd=tmp_path,
        check=True,
        timeout=55,
    )

    # History alone opens the database without performing Service startup recovery.
    previous = History(database)
    (job,) = previous.recent()
    uid = job["id"]
    status, saved = previous.read(uid)
    assert status == "waiting"
    events = [Event.model_validate_json(payload) for _, payload in saved]
    assert [seq for seq, _ in saved] == [e.seq for e in events] == list(range(1, len(saved) + 1))
    assert [e.attempt for e in events if e.kind == "approval"] == [1, 2]
    assert events[-1].kind == "approval"
    assert [e.attempt for e in events if e.data.get("rolled_back")] == [1]
    assert [e.data["returncode"] for e in events if "returncode" in e.data] == [1, 1]

    restarted = Service(Settings(database=database), capacity=1)
    try:
        row = restarted.history.get(uid)
        assert row["status"] == "error" and row["report"] is None
        assert [(p["attempt"], p["decision"], p["outcome"]) for p in row["patches"]] == [
            (1, "approved", "rolled_back"),
            (2, "interrupted", "not_applied"),
        ]
        assert not restarted.respond(uid, 2, True)
        assert not restarted.cancel(uid)
        fresh = restarted.submit(RunRequest(case_id="001"))
        assert _wait(restarted, fresh, "passed")["report"]["status"] == "passed"
        assert restarted.history.read(uid) == ("error", saved)
        assert restarted.history.get(uid) == row
    finally:
        restarted.close()


if __name__ == "__main__":
    _crash_during_review(Path(sys.argv[1]))
