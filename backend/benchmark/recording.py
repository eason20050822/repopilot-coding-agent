"""Observe the frozen repair graph, including failed patches that hang pytest.

The legacy recorder aborts the *whole* matrix on any timeout. A timeout on
the unmodified baseline is still fatal. A timeout caused by a candidate is
already charged to that candidate by the graph, which rejects and rolls it
back. Retain that exact decision, with the original 30 second limit.
"""

from __future__ import annotations

import platform
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from importlib.metadata import version as package_version

from backend.config import Settings
from backend.graph.runner import run_repair
from backend.graph.types import STRATEGIES, Event, Report, RunRequest

from .catalog import available
from .metrics import summarize
from .run_swe_eval import _clean, fingerprint

TIMEOUT = 30


def validate_pytest(report: Report, events: list[Event]) -> None:
    """Account for exactly one baseline and one check per compiled proposal."""
    checks = [e for e in events if "returncode" in e.data]
    proposals = [a for a in report.attempts if a.syntax_ok]
    if (
        report.status not in {"passed", "failed"}
        or not report.baseline_passed
        or not report.baseline_failed
        or len(checks) != 1 + len(proposals)
    ):
        raise RuntimeError("Invalid baseline, terminal status, or pytest count")
    base = checks[0]
    if (
        base.node != "REPRODUCE_BUG"
        or base.data["timed_out"]
        or base.data["skipped"]
        or base.data["returncode"] != 1
        or base.data["failed"] != report.baseline_failed
        or base.data["passed"] != report.baseline_passed
    ):
        raise RuntimeError("Original pytest run incomplete")
    for check, patch in zip(checks[1:], proposals, strict=True):
        data = check.data
        if (
            check.node != "APPLY_AND_VERIFY"
            or check.attempt != patch.number
            or data["timed_out"] != (patch.detail == "pytest timeout")
            or data["timed_out"] != (data["returncode"] == 124)
            or patch.regressions != sorted(set(report.baseline_passed) - set(data["passed"]))
        ):
            raise RuntimeError("Unexpected patch verification accounting")
        if data["timed_out"] and (
            data["duration_ms"] < TIMEOUT * 1000 - 10
            or patch.passed
            or not patch.rolled_back
            or not patch.applied
        ):
            raise RuntimeError("A timed-out proposal must consume its budget, fail and roll back")


def observe(job: tuple[str, str, str]) -> tuple[dict, list[dict]]:
    version, case_id, strategy = job
    events: list[Event] = []
    request = RunRequest(
        case_id=case_id,
        engine="local",
        runner="langgraph",
        strategy=strategy,
        version=version,
        timeout=TIMEOUT,
    )
    report = run_repair(request, settings=Settings(), emit=events.append)
    try:
        validate_pytest(report, events)
    except RuntimeError as error:
        raise RuntimeError(f"{job}: {error} ({report.summary})") from error
    replay = [e.model_dump() for e in events] if strategy == STRATEGIES[-1] else []
    return _clean(report.model_dump()), _clean(replay)


def evaluate(versions: list[str], workers: int) -> tuple[dict, dict]:
    cases = [c.model_dump() for c, _ in available().values()]
    sha = fingerprint(extended=True)
    result = {
        "schema": 3,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_sha256": sha,
        "environment": {
            "Python": platform.python_version(),
            "pytest": package_version("pytest"),
            "LangGraph": package_version("langgraph"),
            "OS": platform.system(),
        },
        "cases": cases,
        "versions": {},
    }
    replays = {}
    for version in versions:
        jobs = [(version, c["id"], s) for c in cases for s in STRATEGIES]
        runs = {c["id"]: {} for c in cases}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for job, (report, events) in zip(jobs, pool.map(observe, jobs), strict=True):
                _, case_id, strategy = job
                runs[case_id][strategy] = report
                if events:
                    replays.setdefault(case_id, {})[version] = events
                timed = [a["number"] for a in report["attempts"] if a["detail"] == "pytest timeout"]
                print(
                    *job, report["status"], len(report["attempts"]), "timeouts", timed, flush=True
                )
        result["versions"][version] = {"metrics": summarize(runs), "runs": runs}
    if sha != fingerprint(extended=True):
        raise RuntimeError("The fixture corpus changed during evaluation")
    return result, replays
