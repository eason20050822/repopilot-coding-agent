"""Evidence adapter for the standalone protocol module. No dataset identifiers or paths."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from .edits import inventory
from .feedback import compress, retry

ENGINE = Path(__file__).resolve().parents[1] / "engine/v4"
ROUNDS = 3


def evidence(issue: str, files: dict[str, str], baseline: dict, earlier: list) -> dict:
    return {
        "issue": issue,
        "files": inventory(files),
        "baseline": compress(baseline),
        "history": [retry(turn) for turn in earlier],
    }


def compose(batch: list[dict]) -> list[dict]:
    if not batch:
        return []
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js 22.12+ is required to run the v4 protocol module")
    result = subprocess.run(
        [node, str(ENGINE / "batch.mjs")],
        input=json.dumps(batch, ensure_ascii=False).encode("utf-8"),
        stdout=subprocess.PIPE,
        check=True,
        timeout=30,
    )
    outputs = json.loads(result.stdout)
    if len(outputs) != len(batch):
        raise ValueError("Incomplete prompt batch")
    return outputs
