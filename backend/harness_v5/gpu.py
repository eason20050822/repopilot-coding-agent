"""A mutually exclusive, local llama.cpp session. No lock stealing or process reuse."""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from backend.config import PROJECT
from backend.harness_v4.local import MODEL, launch, stamp

LOCK = PROJECT.parent / ".gpu_infer.lock"
POLL = 15


def _lock(fd: int) -> None:
    os.lseek(fd, 0, os.SEEK_SET)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def lease(path: Path = LOCK):
    marker = f"{os.getpid()} {uuid4().hex}".encode("ascii")
    start = time.monotonic()
    polls = 0
    while True:
        try:
            fd = os.open(
                path, os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0), 0o600
            )
            break
        except FileExistsError:
            polls += 1
            print("GPU in use. Polling in 15 seconds.", flush=True)
            time.sleep(POLL)
    owned = os.fstat(fd)
    record = {}
    try:
        if os.write(fd, marker) != len(marker):
            raise OSError("Failed to establish GPU ownership")
        _lock(fd)
        record.update(
            acquired=stamp(),
            wait_ms=round(1000 * (time.monotonic() - start)),
            polls=polls,
            poll_seconds=POLL,
        )
        print("GPU acquired", record["acquired"], flush=True)
        yield record
    finally:
        os.close(fd)
        if (
            path.is_symlink()
            or not path.is_file()
            or not os.path.samestat(owned, path.stat())
            or path.read_bytes() != marker
        ):
            raise RuntimeError("GPU lock ownership changed. Refusing to delete another lease")
        path.unlink()
        record["released"] = stamp()
        print("GPU released", record["released"], flush=True)


@contextmanager
def server(runtime: Path, log: Path):
    """Outer finally releases the file only after termination of our private process."""
    with lease() as record:
        with launch(
            runtime / "llama" / "llama-server.exe", runtime / (MODEL + ".gguf"), log
        ) as client:
            record["ready"] = stamp()
            yield client, record
        record["stopped"] = stamp()


def tokenize(client, content: str) -> list[int]:
    payload = {"content": content, "add_special": False, "parse_special": False}
    return client.post("/tokenize", json=payload).raise_for_status().json()["tokens"]
