"""Paired ablations on the local engine. Every row runs real pytest in a fresh copy.

Use the plain Python transition driver so interventions happen at explicit node
boundaries. Require the unmodified Python arm to agree with the LangGraph report.
No scores are inferred from a successful patch or a cached subprocess result.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from time import perf_counter

from backend.config import Settings
from backend.graph.nodes import Runtime, State
from backend.graph.runner import _invoke, _route
from backend.graph.types import Node, Report, RunRequest
from backend.sandbox import Workspace

from .catalog import lookup
from .metrics import aggregate
from .report import ARMS, render
from .run_swe_eval import fingerprint, reference_dir, write

HERE = Path(__file__).resolve().parent


def trial(case_id: str, arm: str) -> Report:
    if arm not in ARMS:
        raise ValueError(arm)
    case, source = lookup(case_id)
    base = RunRequest(case_id=case_id, version="v2", engine="local", runner="python", timeout=30)
    previous = base.model_copy(update={"version": "v1"})
    with Workspace(source) as ws:
        rt = Runtime(
            base,
            case.issue,
            ws,
            Settings(),
            "python",
            "local",
            lambda e: None,
            None,
            lambda: False,
            perf_counter(),
        )
        state: State = {}
        step: Node = "INDEX_REPO"
        for _ in range(10 + 7 * rt.limit):
            # Change exactly one component. Keep the same issue, attempt budget,
            # patch guards, rollback and full test suite in every arm.
            rt.request = base
            if arm == "v1-edits" and step == "PLAN_PATCH":
                rt.request = previous
            if arm == "v1-retrieval" and step in {"INDEX_REPO", "LOCALIZE"}:
                rt.request = previous
            if step == "LOCALIZE":
                if arm == "no-calls":
                    state["index"].calls.clear()
                elif arm == "no-trace":
                    state["evidence"] = ""
                elif arm == "no-exploration":
                    state["visited"] = ()
            state.update(_invoke(state, name=step, rt=rt))
            latest = state.get("latest")
            if latest and latest.timed_out:
                raise RuntimeError(f"{case_id}/{arm}: timeout")
            if step == "FINAL_REPORT":
                return state["report"]
            step = _route(state, name=step)
        raise RuntimeError("Control exceeded transition limit")


def project(report: Report) -> dict:
    """Exclude clocks, temporary directories and OS-specific traceback lines."""
    return {
        "status": report.status,
        "baseline_passed": report.baseline_passed,
        "baseline_failed": report.baseline_failed,
        "full_tokens": report.full_tokens,
        "context_tokens": report.context_tokens,
        "attempts": [a.model_dump(exclude={"detail", "reflection"}) for a in report.attempts],
    }


def evaluate_controls(workers: int, directory: Path = HERE) -> dict:
    published = json.loads((directory / "results.json").read_bytes())
    if published["source_sha256"] != fingerprint():
        raise RuntimeError("Regenerate the main experiment before running controls")
    data = {
        "python": platform.python_version(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_sha256": fingerprint(),
        "arms": {},
    }
    reference = published["versions"]["v2"]["runs"]
    for arm in ARMS:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            reports = dict(
                zip(reference, pool.map(partial(trial, arm=arm), reference), strict=True)
            )
        for case_id, report in reports.items():
            original = Report.model_validate(reference[case_id]["RepoPilot-Full"])
            if report.status not in {"passed", "failed"} or (
                report.baseline_passed != original.baseline_passed
                or report.baseline_failed != original.baseline_failed
            ):
                raise RuntimeError(f"{case_id}/{arm}: baseline or infrastructure error")
            if arm == "reference" and project(original) != project(report):
                raise RuntimeError(f"{case_id}: Python and LangGraph differ")
        stats = aggregate(list(reports.values()))
        data["arms"][arm] = {
            "metrics": stats,
            "runs": {case_id: project(report) for case_id, report in reports.items()},
        }
        print(arm, stats["solved_first"], stats["solved"], stats["regressions"], flush=True)
    if data["source_sha256"] != fingerprint():
        raise RuntimeError("Source changed while measuring controls")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 1))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path, help="Root of the matching main experiment")
    args = parser.parse_args()
    if not 1 <= args.workers <= 12:
        parser.error("workers should be between 1 and 12")
    directory = reference_dir(args.output) if args.check or args.output else HERE
    output = directory / "controls.json"
    if args.check:
        print(f"Read-only comparison against {output}", flush=True)
    data = evaluate_controls(args.workers, directory)
    if args.check:
        if data["arms"] != json.loads(output.read_bytes())["arms"]:
            raise RuntimeError("Control results changed")
    else:
        write(output, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        result = json.loads((directory / "results.json").read_bytes())
        write(
            directory.parents[1] / "docs/SWE_BENCH_REPORT.md", render(result, controls_path=output)
        )


if __name__ == "__main__":
    main()
