"""Check the real ten-minute approval deadline over a loopback-only SSE connection.

Run manually with python -m scripts.approval_soak. Uses its own port, temporary
database and a built-in case. No .env model credentials or live history needed.
"""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import httpx
import uvicorn

from backend.config import Settings
from backend.main import create_app


def exercise(client: httpx.Client) -> None:
    response = client.post("/api/runs", json={"case_id": "001", "hitl": True})
    uid = response.raise_for_status().json()["id"]
    url = f"/api/runs/{uid}"
    cursor = beats = 0
    pending = None
    started = time.monotonic()
    # Reconnect twice using the last persisted event. Count only data, not comments.
    for cycle in range(3):
        with client.stream("GET", url + "/events", headers={"Last-Event-ID": str(cursor)}) as s:
            s.raise_for_status()
            for line in s.iter_lines():
                elapsed = time.monotonic() - started
                if elapsed > 660:
                    raise TimeoutError("HITL deadline was not enforced")
                if line == ": keepalive":
                    beats += 1
                    if beats % 6 == 0:
                        print(f"{elapsed:.1f}s · {beats} keepalives · event {cursor}", flush=True)
                    if cycle == 0 or cycle == 1 and beats >= 30:
                        break
                if not line.startswith("data: "):
                    continue
                payload = json.loads(line[6:])
                if "seq" not in payload:
                    assert payload == {"status": "rejected"}
                    break
                assert payload["seq"] == cursor + 1
                cursor += 1
                if payload["kind"] == "approval":
                    assert pending is None
                    pending = time.monotonic()
                    print(f"Approval requested at event {cursor}", flush=True)
                assert payload["node"] != "APPLY_AND_VERIFY"
        if cycle < 2:
            assert client.get(url).raise_for_status().json()["status"] == "waiting"
            print(f"Resuming after event {cursor}", flush=True)
    assert pending is not None
    wait = time.monotonic() - pending
    record = client.get(url).raise_for_status().json()
    assert 597 <= wait < 640 and beats >= 50
    assert record["status"] == "rejected" and not record["report"]["diff"]
    assert record["patches"][0]["decision"] == "timeout"
    assert record["patches"][0]["outcome"] == "not_applied"
    late = client.post(url + "/decision", json={"attempt": 1, "approved": True})
    assert late.status_code == 409
    print(f"PASS · {wait:.1f}s · {cursor} contiguous events · {beats} keepalives · late HTTP 409")


def main() -> None:
    with TemporaryDirectory(prefix="repopilot-soak-") as temp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        app = create_app(Settings(database=Path(temp) / "history.db"))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            until = time.monotonic() + 15
            while not server.started:
                if not worker.is_alive() or time.monotonic() >= until:
                    raise RuntimeError("Test server failed to start")
                time.sleep(0.05)
            url = f"http://127.0.0.1:{sock.getsockname()[1]}"
            with httpx.Client(base_url=url, trust_env=False, timeout=30) as client:
                exercise(client)
        finally:
            server.should_exit = True
            worker.join(timeout=30)
            assert not worker.is_alive()


if __name__ == "__main__":
    main()
