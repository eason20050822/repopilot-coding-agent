"""Supplementary (post hoc) local model comparison. No changes to the frozen graph.

Only run in an isolated environment you control. Review proposed patches before
execution. The bundled dataset is public. No private repositories are accepted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import httpx

from backend.config import PROJECT, Settings
from backend.graph.runner import run_repair
from backend.graph.types import Report, RunRequest
from backend.sandbox import Workspace
from backend.sandbox.patch import PatchError, apply_diff
from scripts.local_model_bridge import local_bridge

from .catalog import lookup
from .freeze import SEAL, manifest, verify_suite
from .generalization import SPLITS
from .metrics import aggregate
from .recording import TIMEOUT, validate_pytest
from .run_swe_eval import _clean, write
from .verify_patches import verify

MODES = ("native", "function")
ARTIFACTS = [
    PROJECT / "scripts/function_adapter.py",
    PROJECT / "scripts/local_model_bridge.py",
    Path(__file__).resolve(),
    PROJECT / "docs/LOOPBACK_PROTOCOL.md",
]
QWEN = "qwen2.5-coder-7b-instruct-q4_k_m"
WEIGHTS = "509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c"


def consent(source: Path, queue: Path, job: str, diff: str, decisions: list) -> bool:
    """Keep review outside model context. No tests executed by this preflight."""
    sha = hashlib.sha256(diff.encode()).hexdigest()
    try:
        with Workspace(source) as ws:
            apply_diff(ws.root, diff)
    except (PatchError, UnicodeError):
        # The graph must reject these through its normal parser. Never drop a turn.
        decisions.append({"sha256": sha, "status": "not_applicable"})
        return True
    patch = queue / f"{job}.{sha}.patch"
    write(patch, diff)
    print("Review", patch.name, flush=True)
    until = time.monotonic() + 1800
    while time.monotonic() < until:
        for decision in ("approve", "reject"):
            reply = patch.with_suffix("." + decision)
            if reply.is_file() and reply.read_text(encoding="utf-8").strip() == sha:
                decisions.append({"sha256": sha, "status": decision})
                return decision == "approve"
        time.sleep(0.4)
    raise RuntimeError("A patch has not been reviewed")


def trial(identifier: str, mode: str, folder: Path, port: int, key: str, identity: dict) -> dict:
    path = folder / f"{mode}-{identifier}.json"
    if path.is_file():
        saved = json.loads(path.read_bytes())
        if saved["study"] != identity or saved["case"] != identifier or saved["mode"] != mode:
            raise ValueError("Different experiment in output directory")
        return saved
    source = lookup(identifier)[1]
    calls, events, decisions = [], [], []
    req = RunRequest(
        case_id=identifier,
        engine="remote",
        version="v3",
        runner="langgraph",
        max_attempts=3,
        timeout=TIMEOUT,
        hitl=True,
    )
    with local_bridge(mode, port, key, calls.append) as (url, token):
        settings = Settings(base_url=url, api_key=token, model=QWEN)

        def approve(n: int, diff: str) -> bool:
            return consent(source, folder / "review", f"{mode}-{identifier}-{n}", diff, decisions)

        report = run_repair(req, settings=settings, emit=events.append, approve=approve)
    if report.status == "error":
        raise RuntimeError(
            f"Local endpoint or environment error in {mode}/{identifier}: {report.summary}"
        )
    if len(calls) != len(report.attempts) or len(decisions) != len(calls):
        raise RuntimeError("Unaccounted inference")
    if report.status != "rejected":
        validate_pytest(report, events)
    if any(
        row["status"] == "not_applicable" and attempt.applied
        for row, attempt in zip(decisions, report.attempts, strict=True)
    ):
        raise RuntimeError("Unexpected application of non-applicable patch")
    row = _clean(
        {
            "study": identity,
            "case": identifier,
            "mode": mode,
            "report": report.model_dump(),
            "calls": calls,
            "review": decisions,
            "retrievals": [e.data["targets"] for e in events if "targets" in e.data],
            "checks": [{"attempt": e.attempt, **e.data} for e in events if "returncode" in e.data],
        }
    )
    write(path, json.dumps(row, ensure_ascii=False, indent=2) + "\n")
    print(
        mode,
        identifier,
        report.status,
        len(calls),
        "compiled",
        sum(a.syntax_ok for a in report.attempts),
        flush=True,
    )
    return row


def summarize(rows: dict) -> dict:
    baselines = json.loads(SEAL.read_bytes())["baseline"]
    if sorted(rows) != SPLITS["blind"]:
        raise RuntimeError("Missing supplementary model projects")
    reports = []
    for i, row in rows.items():
        r = Report.model_validate(row["report"])
        if (
            r.runner != "langgraph"
            or r.version != "v3"
            or r.engine != "remote"
            or r.strategy != "RepoPilot-Full"
        ):
            raise RuntimeError("Unexpected execution mode")
        if r.status not in {"passed", "failed", "rejected"}:
            raise RuntimeError("Unknown study outcome")
        for k in ("baseline_passed", "baseline_failed"):
            if sorted(getattr(r, k)) != baselines[i][k]:
                raise RuntimeError(f"{i} baseline changed")
        if not 1 <= len(r.attempts) == len(row["review"]) == len(row["calls"]) <= 3:
            raise RuntimeError("Inference calls and attempts differ")
        for a, review in zip(r.attempts, row["review"], strict=True):
            if hashlib.sha256(a.diff.encode()).hexdigest() != review["sha256"]:
                raise RuntimeError("Unreviewed patch hash")
            if a.applied and review["status"] != "approve":
                raise RuntimeError("Missing approval")
        if (r.status == "passed") != bool(r.diff):
            raise RuntimeError("Unverified export")
        reports.append(r)
    metrics = aggregate(reports)
    metrics.update(
        applied=sum(a.applied for r in reports for a in r.attempts),
        compiled=sum(a.syntax_ok for r in reports for a in r.attempts),
        rollbacks=sum(a.rolled_back for r in reports for a in r.attempts),
        timeouts=sum(a.detail == "pytest timeout" for r in reports for a in r.attempts),
        prompt_tokens=sum(
            c["usage"]["prompt_tokens"] for row in rows.values() for c in row["calls"]
        ),
        completion_tokens=sum(
            c["usage"]["completion_tokens"] for row in rows.values() for c in row["calls"]
        ),
        inference_ms=sum(c["inference_ms"] for row in rows.values() for c in row["calls"]),
    )
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18413)
    parser.add_argument("--workers", type=int, choices=[1, 2, 3], default=1)
    parser.add_argument("--output", type=Path, default=PROJECT / ".local/loopback")
    parser.add_argument("--model-file", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Expected a valid loopback port")
    digest = hashlib.sha256()
    with args.model_file.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    if digest.hexdigest() != WEIGHTS:
        parser.error("GGUF digest differs from the published model")
    folder = args.output.resolve()
    queue = folder / "review"
    queue.mkdir(parents=True, exist_ok=True)
    key = os.environ.get("REPOPILOT_LOOPBACK_KEY", "local")
    with httpx.Client(trust_env=False, timeout=15, follow_redirects=False) as client:
        reply = client.get(
            f"http://127.0.0.1:{args.port}/v1/models", headers={"Authorization": "Bearer " + key}
        )
        reply.raise_for_status()
        if QWEN not in {m["id"] for m in reply.json()["data"]}:
            parser.error("Unexpected model alias from the loopback server")
    identity = {
        **verify_suite(),
        "model": QWEN,
        "weights_sha256": WEIGHTS,
        "study_sha256": manifest(ARTIFACTS)["sha256"],
    }
    data = {
        "study": identity,
        "python": platform.python_version(),
        "at": datetime.now(timezone.utc).isoformat(),
        "arms": {},
    }
    for mode in MODES:

        def job(i, arm=mode):
            return trial(i, arm, folder, args.port, key, identity)

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            rows = {row["case"]: row for row in pool.map(job, SPLITS["blind"])}
        data["arms"][mode] = {"runs": rows, "metrics": summarize(rows)}
    # Verification is independent and happens only after both arms have finished.
    for mode, arm in data["arms"].items():
        checks = {
            i: verify((i, row["report"]["diff"]))
            for i, row in arm["runs"].items()
            if row["report"]["status"] == "passed"
        }
        arm["acceptance"] = checks
        print(mode, arm["metrics"], "extra", sum(not c["failed_after"] for c in checks.values()))
    if identity["study_sha256"] != manifest(ARTIFACTS)["sha256"] or any(
        identity[k] != v for k, v in verify_suite().items()
    ):
        raise RuntimeError("Study changed during inference")
    write(folder / "results.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
