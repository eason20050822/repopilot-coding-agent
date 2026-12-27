"""A loopback-only transport for a local OpenAI-compatible model.

Run as a command for interactive RepoPilot use. The instrumented benchmark
opens the same bridge on a random loopback port with a one-use process key.
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from time import perf_counter

import httpx

from .function_adapter import INVALID, propose, request

MAX_BODY = 524288


def complete(body: dict, *, mode: str, endpoint: int, key: str) -> tuple[str, dict]:
    if mode not in ("native", "function") or not 1 <= endpoint <= 65535:
        raise ValueError("Invalid local model configuration")
    original = {field: body[field] for field in ("model", "messages", "temperature", "max_tokens")}
    if original["max_tokens"] != 2048 or original["temperature"] != 0:
        raise ValueError("Unexpected generation budget")
    evidence = json.loads(original["messages"][1]["content"])
    if set(evidence) != {"context", "issue", "previous_attempt"}:
        raise ValueError("Unexpected task data")
    payload = request(original) if mode == "function" else original
    t0 = perf_counter()
    with httpx.Client(trust_env=False, timeout=50, follow_redirects=False) as client:
        with client.stream(
            "POST",
            f"http://127.0.0.1:{endpoint}/v1/chat/completions",
            json=payload,
            headers={"Authorization": "Bearer " + key},
        ) as response:
            response.raise_for_status()
            received = bytearray()
            for chunk in response.iter_bytes():
                received.extend(chunk)
                if len(received) > MAX_BODY:
                    raise ValueError("Excessive response size")
    output = json.loads(received)
    choice = output["choices"][0]
    raw = choice["message"]["content"]
    if not isinstance(raw, str):
        raise ValueError("Incomplete response")
    if mode == "function":
        diff, conversion = propose(original["messages"], raw)
    else:
        diff, conversion = (raw, "native") if raw.strip() else (INVALID, "empty")
    record = {
        "input": payload,
        "response": raw,
        "conversion": conversion,
        "finish_reason": choice.get("finish_reason"),
        "usage": {
            key: value
            for key, value in output.get("usage", {}).items()
            if key in ("completion_tokens", "prompt_tokens")
        },
        "inference_ms": round(1000 * (perf_counter() - t0)),
    }
    return diff, record


def handler(mode: str, endpoint: int, key: str, token: str, record):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if (
                self.path != "/v1/chat/completions"
                or self.headers.get("Origin")
                or not secrets.compare_digest(
                    self.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()
                )
            ):
                self.send_error(403)
                return
            try:
                length = int(self.headers["Content-Length"])
                if not 1 <= length <= MAX_BODY:
                    raise ValueError("Invalid input length")
                body = json.loads(self.rfile.read(length))
                diff, row = complete(body, mode=mode, endpoint=endpoint, key=key)
                record(row)
                response = json.dumps(
                    {"choices": [{"message": {"content": diff, "role": "assistant"}}]},
                    ensure_ascii=False,
                ).encode()
            except (KeyError, TypeError, IndexError, ValueError, RecursionError, httpx.HTTPError):
                self.send_error(502, "Local model request failed")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    return Handler


@contextmanager
def local_bridge(mode: str, endpoint: int, key: str, record):
    token = secrets.token_urlsafe(32)
    with HTTPServer(("127.0.0.1", 0), handler(mode, endpoint, key, token, record)) as server:
        worker = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.15}, daemon=True
        )
        worker.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/v1", token
        finally:
            server.shutdown()
            worker.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18414)
    parser.add_argument("--upstream-port", type=int, default=18413)
    args = parser.parse_args()
    token = os.environ.get("REPOPILOT_API_KEY", "")
    if not token or args.port == args.upstream_port:
        parser.error("Provide REPOPILOT_API_KEY for this bridge and two distinct local ports")
    key = os.environ.get("REPOPILOT_LOOPBACK_KEY", "local")
    with HTTPServer(
        ("127.0.0.1", args.port),
        handler("function", args.upstream_port, key, token, lambda row: None),
    ) as server:
        print(
            f"Local function adapter listening at http://127.0.0.1:{server.server_port}/v1",
            flush=True,
        )
        server.serve_forever()


if __name__ == "__main__":
    main()
