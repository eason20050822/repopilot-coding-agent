"""A private, one-batch llama.cpp server. Never persist credentials or reuse other servers."""

from __future__ import annotations

import hashlib
import os
import secrets
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import httpx

MODEL = "qwen2.5-coder-7b-instruct-q4_k_m"
WEIGHTS = "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"
SERVER = "92b90e0cb66455502177d22ca9857c287c92a93a3e2755f0289796087297d7b8"
OPTIONS = (
    "--offline --no-ui --no-slots --no-agent --parallel 1 --ctx-size 8192 --seed 0 "
    "--device Vulkan0 --gpu-layers 99 --flash-attn on --cache-ram 0 --no-cache-prompt --threads 4"
).split()


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def launch(executable: Path, weights: Path, log: Path):
    if file_digest(executable) != SERVER or file_digest(weights) != WEIGHTS:
        raise ValueError("Expected the pinned Windows Vulkan b13731 build and Q4_K_M file")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    token = secrets.token_hex(32)
    with tempfile.TemporaryDirectory(prefix="rp-llama-") as temp, log.open("ab") as stream:
        key = Path(temp) / "auth"
        key.write_text(token + "\n", encoding="ascii")
        args = [
            str(executable.resolve()),
            "-m",
            str(weights.resolve()),
            "--alias",
            MODEL,
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--api-key-file",
            str(key),
            *OPTIONS,
        ]
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("LLAMA_")}
        child = subprocess.Popen(
            args,
            cwd=executable.resolve().parent,
            env=env,
            stdout=stream,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                headers={"Authorization": "Bearer " + token},
                trust_env=False,
                follow_redirects=False,
                timeout=180,
            ) as client:
                deadline = time.monotonic() + 150
                while time.monotonic() < deadline:
                    if child.poll() is not None:
                        raise RuntimeError(f"Startup failed; inspect {log.name}")
                    try:
                        if client.get("/health", timeout=2).status_code == 200:
                            models = client.get("/v1/models").raise_for_status().json()["data"]
                            if MODEL not in {m["id"] for m in models}:
                                raise ValueError("Unexpected local model alias")
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.4)
                else:
                    raise TimeoutError("Local model failed to become ready")
                print("loopback ready", port, child.pid, stamp(), flush=True)
                yield client
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            print("loopback stopped", child.pid, stamp(), flush=True)


def completion(client: httpx.Client, body: dict) -> dict:
    """No retry or repair request. Caller reserves the turn on disk before issuing it."""
    if body["model"] != MODEL or body["max_tokens"] != 2048 or body["temperature"] != 0:
        raise ValueError("Unexpected request budget")
    start = stamp()
    clock = time.perf_counter()
    response = client.post("/v1/chat/completions", json=body)
    elapsed = round((time.perf_counter() - clock) * 1000)
    if response.status_code != 200:
        raise RuntimeError(f"Local endpoint returned HTTP {response.status_code}")
    return {
        "started_at": start,
        "inference_ms": elapsed,
        "request": body,
        "response": response.json(),
    }
