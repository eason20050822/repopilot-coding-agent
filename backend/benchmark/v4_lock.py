"""Independent seal. No exclusions or edits to the earlier solver boundaries."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from backend.config import PROJECT
from backend.harness_v4.local import MODEL, OPTIONS, SERVER, WEIGHTS, file_digest

from . import transfer
from .freeze import HERE, manifest, verify_suite
from .v4_history import HISTORY, ORIGINAL

LOCK = HERE / "v4_freeze.json"
TAG = "v4-harness-protocol"
OUTPUT = HISTORY / "v4_harness.json"
BINDINGS = (
    "v4_history.py",
    "v4_lock.py",
    "v4_acceptance.py",
    "v4_properties.py",
    "v4_harness.py",
    "v4_verify.py",
    "transfer.py",
    "transfer_acceptance.py",
    "transfer_checks.py",
    "v3_acceptance.py",
    "verify_patches.py",
    "generalization.py",
    "recording.py",
    "v4_inputs.json",
    "experiments/transfer.json",
    "blind_manifest.json",
    "v3_freeze.json",
)


def current() -> dict:
    inputs = [HERE / filename for filename in BINDINGS]
    inputs += [
        PROJECT / "docs/V4_HARNESS_PROTOCOL.md",
        PROJECT / "scripts/function_adapter.py",
        PROJECT / "scripts/structured_bridge.py",
        PROJECT / "tests/test_v4_harness.py",
    ]
    for folder in ("backend/harness_v4", "backend/engine/v4"):
        inputs += [
            p
            for p in (PROJECT / folder).rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
        ]
    for name, expected in ORIGINAL.items():
        if file_digest(HISTORY / f"{name}.json") != expected:
            raise RuntimeError(f"Historical archive changed: {name}")
    return {
        "protocol": TAG,
        "harness": manifest(inputs, PROJECT),
        **verify_suite(),
        "prior_archives": ORIGINAL,
        "quix_commit": transfer.COMMIT,
        "quix_sha256": transfer.FILES_SHA256,
        "model": MODEL,
        "weights_sha256": WEIGHTS,
        "server_sha256": SERVER,
        "server_options": OPTIONS,
    }


def identity() -> dict:
    seal = current()
    if json.loads(LOCK.read_bytes()) != seal:
        raise ValueError("V4 protocol or its inputs differ from the original seal")
    summary = {k: v for k, v in seal.items() if k != "harness"}
    return {**summary, "harness_sha256": seal["harness"]["sha256"]}


def revision() -> str:
    def git(*argv: str) -> str:
        return subprocess.check_output(["git", *argv], cwd=PROJECT).decode().strip()

    commit = git("rev-parse", "--verify", f"refs/tags/{TAG}^{{commit}}")
    sealed = git("show", commit + ":" + LOCK.relative_to(PROJECT).as_posix())
    if json.loads(sealed) != current():
        raise ValueError("Use the published protocol tag before sampling")
    return commit


def register(path: Path = LOCK) -> None:
    # Creating a different experiment requires a different version and seal.
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(current(), indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    register()
