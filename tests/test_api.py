"""HTTP contracts shared by the desktop console and clients resuming an SSE stream."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Thread

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from backend.api import create_app
from backend.config import Settings
from backend.engine.remote import Proposal
from backend.graph.types import Event, Report
from backend.sandbox.patch import make_diff


def test_isolated_entry_points_do_not_load_the_desktop_project(tmp_path):
    # A user's old .env may reference a directory which has since moved.
    env = dict(os.environ, REPOPILOT_TRUSTED_REPOS=str(tmp_path / "missing"))
    code = "import backend.api, scripts.approval_soak, scripts.browser_server"
    subprocess.run([sys.executable, "-c", code], env=env, check=True, timeout=30)


@pytest.fixture
def settings(tmp_path):
    project = (tmp_path / "trusted project").resolve()
    project.mkdir()
    (project / "quota.py").write_text(
        "def allowed(amount, cap):\n    return amount < cap\n", encoding="utf-8"
    )
    (project / "test_quota.py").write_text(
        "from quota import allowed\n\n"
        "def test_limit():\n    assert allowed(3, 3)\n\n"
        "def test_above():\n    assert not allowed(4, 3)\n",
        encoding="utf-8",
    )
    return Settings(trusted=(project,), database=tmp_path / "history" / "audit.sqlite3")


@pytest.fixture
def api(settings):
    with TestClient(create_app(settings), base_url="http://127.0.0.1:8765") as client:
        yield client


def submit(client, **payload):
    response = client.post("/api/runs", json=payload)
    assert response.status_code == 202, response.text
    return "/api/runs/" + response.json()["id"]


def wait_status(client, url: str, expected: str, *, min_patches=0):
    """Wait for a durable state, never for an estimated pytest execution time."""
    deadline = time.monotonic() + 25
    while True:
        reply = client.get(url)
        assert reply.status_code == 200
        row = reply.json()
        if row["status"] == expected and len(row["patches"]) >= min_patches:
            return row
        assert row["status"] in {"running", "waiting"} and time.monotonic() < deadline, row
        time.sleep(0.025)


def parse_sse(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-store"
    fields = {}
    for line in response.iter_lines():
        if line.startswith(":"):
            continue
        if line:
            key, value = line.split(": ", maxsplit=1)
            fields[key] = value
        elif fields:
            data = json.loads(fields["data"])
            if fields.get("event") != "done":
                assert int(fields["id"]) == Event.model_validate(data).seq
            yield data
            fields = {}


@contextmanager
def live_http(settings):
    # TestClient buffers the complete ASGI response. A real loopback socket is
    # necessary to disconnect at an approval before the worker can finish.
    config = uvicorn.Config(
        create_app(settings),
        host="127.0.0.1",
        port=0,
        log_config=None,
        access_log=False,
        ws="none",
        timeout_graceful_shutdown=5,
    )
    server = uvicorn.Server(config)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert worker.is_alive() and time.monotonic() < deadline
                time.sleep(0.01)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}", timeout=20, trust_env=False
            ) as client:
                yield client
        finally:
            server.should_exit = True
            worker.join(timeout=15)
            assert not worker.is_alive()


def test_live_disconnect_at_approval_and_resume_from_last_event_id(settings):
    with live_http(settings) as client:
        # Pin the single-approval transcript to its original solver.
        url = submit(
            client, case_id="001", version="v2", hitl=True, runner="langgraph", engine="local"
        )
        seen = []
        with client.stream("GET", url + "/events") as stream:
            for event in parse_sse(stream):
                seen.append(event)
                if event["kind"] == "approval":
                    break
        assert seen[-1]["node"] == "HITL_APPROVAL"
        assert any(e["kind"] == "line" and e["node"] == "REPRODUCE_BUG" for e in seen)
        assert not any(e["node"] == "APPLY_AND_VERIFY" for e in seen)
        waiting = wait_status(client, url, "waiting")
        assert waiting["patches"][0]["decision"] is None
        diff = next(e["data"]["diff"] for e in seen if "diff" in e["data"])
        assert waiting["patches"][0]["diff"] == diff

        decision = {"attempt": seen[-1]["attempt"], "approved": True}
        endpoint = url + "/decision"
        assert client.post(endpoint, json={**decision, "attempt": 2}).status_code == 409
        assert client.post(endpoint, json={**decision, "approved": "yes"}).status_code == 422
        assert client.post(endpoint, json=decision).status_code == 200
        assert client.post(endpoint, json=decision).status_code == 409
        cursor = seen[-1]["seq"]
        with client.stream(
            "GET", url + "/events?after=1", headers={"Last-Event-ID": str(cursor)}
        ) as stream:
            tail = list(parse_sse(stream))
        assert tail.pop() == {"status": "passed"}
        assert tail[0]["seq"] == cursor + 1
        assert any(e["node"] == "APPLY_AND_VERIFY" and e["kind"] == "line" for e in tail)
        complete = seen + tail
        assert [e["seq"] for e in complete] == list(range(1, len(complete) + 1))
        assert complete[-1]["kind"] == "result"
        detail = client.get(url).json()
        assert detail["report"] == complete[-1]["data"]["report"]
        assert Report.model_validate(detail["report"]).diff == diff
        assert detail["patches"] == [
            {"attempt": 1, "diff": diff, "decision": "approved", "outcome": "passed"}
        ]
        assert client.get("/api/runs?limit=1").json()[0]["id"] == detail["id"]

    # A fresh application has no in-memory copy of this run.
    with TestClient(create_app(settings)) as reopened:
        assert reopened.get(url).json() == detail
        last = len(complete)
        request = reopened.get(url + f"/events?after={last - 1}", headers={"Last-Event-ID": "1"})
        assert list(parse_sse(request)) == [complete[-1], {"status": "passed"}]
        assert list(parse_sse(reopened.get(url + f"/events?after={last}"))) == [
            {"status": "passed"}
        ]
        assert reopened.post(url + "/cancel").status_code == 409


def test_v3_retried_patch_requires_a_new_approval(api):
    url = submit(api, case_id="001", hitl=True, runner="langgraph")
    endpoint = url + "/decision"
    first = wait_status(api, url, "waiting", min_patches=1)
    assert api.post(endpoint, json={"attempt": 1, "approved": True}).status_code == 200
    second = wait_status(api, url, "waiting", min_patches=2)
    assert second["patches"][0]["outcome"] == "rolled_back"
    assert first["patches"][0]["diff"] != second["patches"][1]["diff"]
    assert api.post(endpoint, json={"attempt": 1, "approved": True}).status_code == 409
    assert api.post(endpoint, json={"attempt": 2, "approved": True}).status_code == 200
    final = wait_status(api, url, "passed")
    assert final["report"]["version"] == "v3"
    assert final["report"]["diff"] == second["patches"][1]["diff"]


def test_parallel_approvals_do_not_leak_across_tasks_or_exceed_capacity(api):
    urls = [submit(api, case_id="001", version="v2", hitl=True, runner="python") for _ in range(3)]
    for url in urls:
        wait_status(api, url, "waiting")
    assert api.post("/api/runs", json={"case_id": "001"}).status_code == 429
    assert len(api.get("/api/runs").json()) == len(urls)
    assert api.post(urls[0] + "/cancel").status_code == 200
    assert (
        api.post(urls[1] + "/decision", json={"attempt": 1, "approved": False}).status_code == 200
    )
    assert wait_status(api, urls[2], "waiting")["patches"][0]["decision"] is None
    assert api.post(urls[2] + "/decision", json={"attempt": 1, "approved": True}).status_code == 200

    for url, status, decision in zip(
        urls,
        ("cancelled", "rejected", "passed"),
        ("cancelled", "rejected", "approved"),
        strict=True,
    ):
        row = wait_status(api, url, status)
        assert row["patches"][0]["decision"] == decision
        assert row["report"]["status"] == status
        if decision != "approved":
            assert row["patches"][0]["outcome"] == "not_applied"
            assert row["report"]["diff"] == ""
            assert not row["report"]["attempts"][0]["applied"]
            events = list(parse_sse(api.get(url + "/events")))
            assert events[-1] == {"status": status}
            assert all(e["node"] != "APPLY_AND_VERIFY" for e in events[:-1])


def test_trusted_project_exact_match_and_source_preservation(api, settings):
    project = settings.trusted[0]
    before = {f.name: f.read_bytes() for f in project.iterdir()}
    issue = "allowed should permit a request at the exact cap."
    for path in (project.parent, project / "subdir", project / "..", Path("relative")):
        reply = api.post("/api/runs", json={"path": str(path), "issue": issue})
        assert reply.status_code == 400
        assert str(project) not in reply.text
    assert api.get("/api/runs").json() == []
    url = submit(api, path=str(project), issue=issue, engine="auto")
    row = wait_status(api, url, "passed")
    assert row["title"] == issue
    assert row["case_id"] is None
    assert row["report"]["engine"] == "local"
    assert row["patches"][0]["decision"] == "auto"
    assert row["report"]["diff"].startswith("--- a/quota.py")
    assert {f.name: f.read_bytes() for f in project.iterdir()} == before


def test_stale_approval_cannot_release_a_later_attempt(api, settings, monkeypatch):
    # Fix only the proposal order. The graph, patching, two pytest verifications,
    # rollback and audit all use the real implementations.
    project = settings.trusted[0]
    before = (project / "quota.py").read_text("utf-8")
    proposals = iter(
        Proposal(make_diff("quota.py", before, before.replace("<", op)), "test", "quota.py", "")
        for op in (">", "<=")
    )
    monkeypatch.setattr("backend.graph.nodes.synthesize", lambda *args, **kwargs: next(proposals))
    url = submit(api, path=str(project), issue="Allow the exact limit", hitl=True, runner="python")
    endpoint = url + "/decision"
    wait_status(api, url, "waiting", min_patches=1)
    first = {"attempt": 1, "approved": True}
    assert api.post(endpoint, json=first).status_code == 200
    second = wait_status(api, url, "waiting", min_patches=2)
    assert second["patches"][1]["decision"] is None
    assert api.post(endpoint, json=first).status_code == 409
    assert api.post(endpoint, json={"attempt": 2, "approved": True}).status_code == 200
    final = wait_status(api, url, "passed")
    assert [p["outcome"] for p in final["patches"]] == ["rolled_back", "passed"]
    assert final["report"]["attempts"][0]["regressions"]
    assert final["report"]["diff"] == second["patches"][1]["diff"]
    assert (project / "quota.py").read_text("utf-8") == before


def test_health_catalog_cors_host_and_body_limits(api):
    origin = "http://127.0.0.1:5173"
    response = api.options(
        "/api/runs",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type,Last-Event-ID",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert api.get("/api/health").json()["trusted_count"] == 1
    assert any(c["id"] == "001" for c in api.get("/api/cases").json())
    for route in ("/api/runs", "/mcp/"):
        assert api.post(route, headers={"Origin": "https://example.org"}).status_code == 403
        assert api.post(route, headers={"Host": "example.org"}).status_code == 400
        assert api.post(route, content=b"x" * (512 * 1024 + 1)).status_code == 413
    assert api.get("/api/runs").json() == []


def test_mounted_mcp_audit_and_private_configuration(tmp_path):
    secret = "server-only-test-value"
    settings = Settings(
        api_key=secret, base_url="https://model.invalid/v1", database=tmp_path / "audit.sqlite"
    )
    assert secret not in repr(settings)
    with TestClient(create_app(settings), base_url="http://localhost:8765") as client:
        health = client.get("/api/health").json()
        assert health["remote_configured"] is True
        rejected = client.post(
            "/mcp/",
            headers={"Accept": "application/json, text/event-stream"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {
                    "name": "read_code_slice",
                    "arguments": {"path": "../outside.py", "start": 1, "end": 4},
                },
            },
        )
        assert rejected.status_code == 200
        assert rejected.json()["result"]["isError"] is True
        inspector = client.get("/api/tools").json()
        assert len(inspector["tools"]) == 6
        assert inspector["audit"][-1]["status"] == "blocked"
        assert inspector["audit"][-1]["tool"] == "read_code_slice"
        public = json.dumps([health, inspector, rejected.json()])
        assert secret not in public and settings.base_url not in public


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({}, 422),
        ({"case_id": "001", "path": "other"}, 422),
        ({"path": "project"}, 422),
        ({"case_id": "../"}, 422),
        ({"case_id": "999"}, 400),
        ({"case_id": "001", "timeout": -1}, 422),
        ({"case_id": "001", "max_attempts": 6}, 422),
        ({"case_id": "001", "engine": "remote"}, 400),
        ({"case_id": "001", "base_url": "https://model.invalid"}, 422),
    ],
)
def test_invalid_runs_leave_no_audit_or_worker(api, body, code):
    assert api.post("/api/runs", json=body).status_code == code
    assert api.get("/api/runs").json() == []


def test_unknown_runs_and_invalid_cursors(api):
    url = "/api/runs/unknown"
    assert api.get(url).status_code == 404
    assert api.get(url + "/events").status_code == 404
    assert api.post(url + "/decision", json={"attempt": 1, "approved": True}).status_code == 409
    assert api.post(url + "/cancel").status_code == 409
    assert api.get(url + "/events?after=-1").status_code == 422
    assert api.get(url + f"/events?after={2**63}").status_code == 422
    assert api.get(url + "/events", headers={"Last-Event-ID": str(2**63)}).status_code == 422
    assert api.get(url + "/events", headers={"Last-Event-ID": "abc"}).status_code == 422
    assert api.get("/api/runs?limit=0").status_code == 422


def test_invalid_body_does_not_echo_client_secrets_or_paths(api):
    marker = "private-client-canary"
    for payload in ({"case_id": "001", "api_key": marker}, {"case_id": "001", "path": marker}):
        response = api.post("/api/runs", json=payload)
        assert response.status_code == 422
        assert marker not in response.text
        details = response.json()["detail"]
        if isinstance(details, list):
            assert all("input" not in error and "ctx" not in error for error in details)


def test_chunked_request_enforces_total_size_without_content_length(api):
    # A streaming iterator causes HTTPX to use chunked transfer. Each individual
    # chunk is smaller than the allowed limit, but together they exceed it.
    request = api.build_request(
        "POST",
        "/api/runs",
        content=iter([b" " * (256 * 1024), b" " * (256 * 1024), b'{"case_id":"001"}']),
        headers={"Content-Type": "application/json"},
    )
    assert "content-length" not in request.headers
    assert api.send(request).status_code == 413
    assert api.get("/api/runs").json() == []
