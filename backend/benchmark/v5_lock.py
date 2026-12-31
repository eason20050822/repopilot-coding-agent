"""Pre-inference manifest. The v3 and v4 manifests keep their original boundaries."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from backend.config import PROJECT
from backend.harness_v4.local import file_digest

from . import v4_lock
from .freeze import HERE, manifest

TAG = "v5-trace-delta-freeze"
LOCK = HERE / "v5_freeze.json"
OUTPUT = HERE / "experiments/v5_trace_delta.json"
HISTORY = "f5bf972859068819a094eba737ee112863df64d9868eec86dc312b3805080741"
BINDINGS = (
    "v5_lock.py",
    "v5_stats.py",
    "v5_study.py",
    "v5_verify.py",
    "v5_design.py",
    "v4_freeze.json",
    "blind_families.json",
)
TESTS = ("edits", "trace", "worker", "ranking", "stats", "gpu", "study", "verify")


def current() -> dict:
    prior = v4_lock.identity()
    if file_digest(v4_lock.OUTPUT) != HISTORY:
        raise ValueError("The historical v4 receipt archive has changed")
    files = [HERE / name for name in BINDINGS]
    files += [PROJECT / f"tests/test_v5_{name}.py" for name in TESTS]
    files += [PROJECT / "docs/V5_TRACE_DELTA_PROTOCOL.md"]
    files += list((PROJECT / "backend/harness_v5").rglob("*.py"))
    return {
        "protocol": TAG,
        "harness": manifest(files),
        "historical_v4_sha256": HISTORY,
        "prior": prior,
    }


def identity() -> dict:
    expected = current()
    if json.loads(LOCK.read_bytes()) != expected:
        raise ValueError("The v5 harness, input or scoring plan differs from its seal")
    result = {k: v for k, v in expected.items() if k != "harness"}
    return {**result, "harness_sha256": expected["harness"]["sha256"]}


def registered() -> dict:
    """A working directory alone cannot authorize inference. A matching tag is required."""

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=PROJECT).strip().decode("utf8")

    ref = f"refs/tags/{TAG}^{{commit}}"
    commit = git("rev-parse", "--verify", ref)
    locked = json.loads(git("show", f"{commit}:{LOCK.relative_to(PROJECT).as_posix()}"))
    if locked != current():
        raise ValueError("Tag and working harness do not match")
    return {**identity(), "protocol_commit": commit}


def register(path: Path = LOCK) -> None:
    payload = json.dumps(current(), ensure_ascii=False, indent=2) + "\n"
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(payload)


if __name__ == "__main__":
    register()
