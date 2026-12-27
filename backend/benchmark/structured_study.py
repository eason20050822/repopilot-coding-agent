"""Optional JSON body experiment on the already public 30 projects."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from backend.config import PROJECT, Settings
from backend.graph.runner import run_repair
from backend.graph.types import RunRequest
from scripts.structured_bridge import bridge

from .catalog import lookup
from .freeze import manifest, verify_suite
from .generalization import SPLITS
from .loopback_study import ARTIFACTS, QWEN, WEIGHTS, consent, summarize
from .recording import TIMEOUT, validate_pytest
from .run_swe_eval import _clean, write
from .verify_patches import verify

METHOD = "body"
CODE = ARTIFACTS + [
    Path(__file__).resolve(),
    PROJECT / "scripts/structured_bridge.py",
    PROJECT / "docs/STRUCTURED_PROTOCOL.md",
]


def identity() -> dict:
    return {
        **verify_suite(),
        "model": QWEN,
        "weights_sha256": WEIGHTS,
        "study_sha256": manifest(CODE)["sha256"],
    }


def trial(identifier, folder, port, key, study):
    path = folder / f"{METHOD}-{identifier}.json"
    if path.is_file():
        saved = json.loads(path.read_bytes())
        if saved["study"] != study or saved["case"] != identifier or saved["mode"] != METHOD:
            raise ValueError("Different experiment in output directory")
        return saved
    source = lookup(identifier)[1]
    calls, events, decisions = [], [], []
    request = RunRequest(
        case_id=identifier,
        engine="remote",
        version="v3",
        runner="langgraph",
        max_attempts=3,
        timeout=TIMEOUT,
        hitl=True,
    )
    with bridge(port, key, calls.append) as (url, token):
        settings = Settings(base_url=url, api_key=token, model=QWEN)

        def approve(n, diff):
            return consent(source, folder / "review", f"{METHOD}-{identifier}-{n}", diff, decisions)

        report = run_repair(request, settings=settings, emit=events.append, approve=approve)
    if report.status == "error":
        raise RuntimeError(f"Endpoint/environment failure on {identifier}: {report.summary}")
    if len(calls) != len(decisions) or len(calls) != len(report.attempts):
        raise RuntimeError("Unexpected inference count")
    if report.status != "rejected":
        validate_pytest(report, events)
    if any(
        a.applied and d["status"] != "approve"
        for d, a in zip(decisions, report.attempts, strict=True)
    ):
        raise RuntimeError("Unapproved application")
    row = _clean(
        {
            "study": study,
            "case": identifier,
            "mode": METHOD,
            "report": report.model_dump(),
            "calls": calls,
            "review": decisions,
            "retrievals": [e.data["targets"] for e in events if "targets" in e.data],
            "checks": [{"attempt": e.attempt, **e.data} for e in events if "returncode" in e.data],
        }
    )
    write(path, json.dumps(row, ensure_ascii=False, indent=2) + "\n")
    print(
        METHOD,
        identifier,
        report.status,
        len(calls),
        "compiled",
        sum(a.syntax_ok for a in report.attempts),
        flush=True,
    )
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18413)
    parser.add_argument("--workers", type=int, choices=[1, 2], default=2)
    parser.add_argument("--output", type=Path, default=PROJECT / ".local/body")
    parser.add_argument("--model-file", type=Path, required=True)
    args = parser.parse_args()
    digest = hashlib.sha256()
    with args.model_file.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    if digest.hexdigest() != WEIGHTS or not 1 <= args.port <= 65535:
        parser.error("Check the GGUF digest and local upstream port")
    key = os.environ["REPOPILOT_LOOPBACK_KEY"]
    folder = args.output.resolve()
    (folder / "review").mkdir(parents=True, exist_ok=True)
    study = identity()
    started = datetime.now(timezone.utc).isoformat()

    def job(i):
        return trial(i, folder, args.port, key, study)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = {row["case"]: row for row in pool.map(job, SPLITS["blind"])}
    metrics = summarize(rows)
    checks = {
        i: verify((i, row["report"]["diff"]))
        for i, row in rows.items()
        if row["report"]["status"] == "passed"
    }
    if study != identity():
        raise RuntimeError("Experiment inputs changed")
    data = {
        "study": study,
        "at": started,
        "python": platform.python_version(),
        "arms": {METHOD: {"runs": rows, "metrics": metrics, "acceptance": checks}},
    }
    write(folder / "results.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print(METHOD, metrics, "verified", sum(not c["failed_after"] for c in checks.values()))


if __name__ == "__main__":
    main()
