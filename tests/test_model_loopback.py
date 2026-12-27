"""End-to-end remote mode over local TCP, without a provider, SDK mock or real key."""

from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from backend.config import Settings
from backend.graph.types import RunRequest
from backend.sandbox.patch import make_diff
from backend.service import Service

TOKEN = "synthetic-loopback-credential"
ISSUE = "quota 应接受恰好达到上限的订单"
SOURCE = "def quota(count, limit):\n    return count < limit\n"
BAD = make_diff("orders.py", SOURCE, SOURCE.replace("count < limit", "True"))
GOOD = make_diff("orders.py", SOURCE, SOURCE.replace("<", "<="))


@pytest.fixture
def endpoint(tmp_path):
    project = tmp_path / "orders"
    project.mkdir()
    (project / "orders.py").write_text(SOURCE, encoding="utf-8", newline="\n")
    (project / "test_orders.py").write_text(
        "from orders import quota\n"
        "# acceptance-source-canary\n"
        "def test_equal(): assert quota(5, 5)\n"
        "def test_above(): assert not quota(6, 5)\n",
        encoding="utf-8",
    )
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            authenticated = self.headers.get("Authorization") == f"Bearer {TOKEN}"
            calls.append((self.path, authenticated, body))
            if body["model"] == "rate-limited":
                status, response = 429, {"error": "private-provider-message " + TOKEN}
            else:
                evidence = json.loads(body["messages"][1]["content"])
                # Require the actual regression and discarded diff before correcting it.
                previous = evidence["previous_attempt"]
                diff = GOOD if BAD in previous and "test_above" in previous else BAD
                status, response = 200, {"choices": [{"message": {"content": diff}}]}
            raw = json.dumps(response).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield project.resolve(), f"http://127.0.0.1:{server.server_port}/v1", calls
        finally:
            server.shutdown()
            thread.join(timeout=5)
            assert not thread.is_alive()


@pytest.mark.parametrize("model", ["feedback-driven", "rate-limited"])
def test_real_chat_completions_and_audited_approval(endpoint, model, caplog):
    project, base_url, calls = endpoint
    settings = Settings(
        api_key=TOKEN,
        base_url=base_url,
        model=model,
        trusted=(project,),
        database=project.parent / "history.db",
    )
    service = Service(settings, approval_timeout=10)
    approvals = []
    try:
        uid = service.submit(
            RunRequest(
                path=str(project), issue=ISSUE, engine="remote", runner="langgraph", hitl=True
            )
        )
        deadline = time.monotonic() + 25
        while True:
            row = service.history.get(uid)
            if row["status"] not in {"running", "waiting"}:
                break
            assert time.monotonic() < deadline, row["status"]
            if row["status"] == "waiting" and len(row["patches"]) > len(approvals):
                patch = row["patches"][-1]
                approvals.append(patch["diff"])
                assert service.respond(uid, patch["attempt"], True)
            time.sleep(0.025)
    finally:
        service.close()

    audit = json.dumps([row, service.history.read(uid)]) + caplog.text
    assert TOKEN not in audit and "private-provider-message" not in audit
    assert (project / "orders.py").read_bytes() == SOURCE.encode()
    assert TOKEN not in json.dumps(calls) and "acceptance-source-canary" not in json.dumps(calls)
    prompts = []
    for path, authenticated, body in calls:
        assert path == "/v1/chat/completions" and authenticated
        assert body["model"] == model and body["temperature"] == 0 and body["max_tokens"] > 0
        system, user = body["messages"]
        assert system["role"] == "system" and user["role"] == "user"
        prompt = json.loads(user["content"])
        assert prompt["issue"] == ISSUE and SOURCE in prompt["context"]
        assert "test_orders.py" not in prompt["context"]
        prompts.append(prompt)
    report = row["report"]
    assert report["engine"] == "remote" and report["runner"] == "langgraph"
    if model == "rate-limited":
        assert len(calls) == 1 and not approvals and not row["patches"]
        assert row["status"] == "error" and report["summary"] == "Model HTTP 429"
        return
    assert len(calls) == 2 and approvals == [BAD, GOOD]
    assert row["status"] == "passed" and report["diff"] == GOOD
    first, second = report["attempts"]
    assert first["regressions"] == ["test_orders.py::test_above"]
    assert first["rolled_back"] and second["passed"]
    assert not prompts[0]["previous_attempt"]
    assert prompts[1]["previous_attempt"] == first["reflection"] + "\n" + BAD
    assert [p["decision"] for p in row["patches"]] == ["approved", "approved"]
    assert [p["outcome"] for p in row["patches"]] == ["rolled_back", "passed"]
