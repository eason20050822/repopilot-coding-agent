"""Post-hoc exhaustive single-diff audit, separate from the registered three turns.

Record inputs or ranked candidates for synthesis during a real replay, return from the graph, and
only then enumerate the other proposals for those same retrievals. The observer
never changes a score, proposal, return value or tool budget in the solver.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from backend.config import Settings
from backend.engine import local
from backend.engine.v3 import search
from backend.graph.runner import run_repair
from backend.graph.types import RunRequest
from backend.sandbox import Workspace
from backend.sandbox.patch import PatchError, apply_diff, make_diff

from .catalog import lookup
from .freeze import verify_suite
from .generalization import SPLITS
from .recording import TIMEOUT, validate_pytest
from .run_swe_eval import write
from .v3_analysis import FULL, STORE
from .verify_patches import digest, verify

OUTPUT = STORE / "candidate_audit.json"


def candidates_for(case: str, reference: dict) -> dict:
    calls = []

    def capture(frame, event, arg):
        if event == "call" and frame.f_code is local.synthesize.__code__:
            row = frame.f_locals
            if row["version"] != "v2":
                raise RuntimeError("Unexpected search version")
            calls.append((row["ctx"], row["issue"], row["evidence"], set(row["tried"])))

    events = []
    before = sys.getprofile()
    sys.setprofile(capture)
    try:
        report = run_repair(
            RunRequest(
                case_id=case, version="v2", runner="langgraph", engine="local", timeout=TIMEOUT
            ),
            settings=Settings(),
            emit=events.append,
        )
    finally:
        sys.setprofile(before)
    validate_pytest(report, events)
    if (
        report.status != reference["status"]
        or report.baseline_failed != reference["baseline_failed"]
        or report.baseline_passed != reference["baseline_passed"]
        or [a.diff for a in report.attempts] != [a["diff"] for a in reference["attempts"]]
        or not len(report.attempts) <= len(calls) <= 3
        or len(calls) != sum("targets" in e.data for e in events)
    ):
        raise RuntimeError("Instrumented search differs from registered evaluation")
    pool = {}
    root = lookup(case)[1]
    for iteration, (ctx, issue, trace, tried) in enumerate(calls, 1):
        seen = set()
        fresh = None
        for weight, snippet, source, edit in sorted(
            local._candidates(ctx, issue, "v2", trace), key=lambda t: -t[0]
        ):
            original = (root / snippet.path).read_text(encoding="utf-8")
            after = local._splice(original, snippet, source, edit)
            if original == after:
                continue
            diff = make_diff(snippet.path, original, after)
            if not diff or diff in seen:
                continue
            seen.add(diff)
            if diff not in tried and fresh is None:
                fresh = diff
            row = pool.setdefault(
                diff,
                {
                    "diff": diff,
                    "sha256": digest(diff),
                    "tried": any(a.diff == diff for a in report.attempts),
                    "rule": edit.rule,
                    "target": snippet.key.rstrip(":"),
                    "ranks": [],
                },
            )
            row["ranks"].append([iteration, len(seen), weight])
        expected = (
            report.attempts[iteration - 1].diff if iteration <= len(report.attempts) else None
        )
        if fresh != expected:
            raise RuntimeError(f"Proposal enumeration changed for {case}")
    return {"retrievals": len(calls), "candidates": list(pool.values())}


def v3_candidates(case: str, reference: dict) -> dict:
    """Replay once, freeze decisions, then render ranked base plans without executing them."""
    snapshots = []

    def capture(frame, event, arg):
        if event == "return" and frame.f_code is search.candidates.__code__:
            snapshots.append(list(arg))

    events = []
    before = sys.getprofile()
    sys.setprofile(capture)
    try:
        report = run_repair(
            RunRequest(
                case_id=case, version="v3", runner="langgraph", engine="local", timeout=TIMEOUT
            ),
            settings=Settings(),
            emit=events.append,
        )
    finally:
        sys.setprofile(before)
    validate_pytest(report, events)
    if (
        report.status != reference["status"]
        or report.baseline_failed != reference["baseline_failed"]
        or report.baseline_passed != reference["baseline_passed"]
        or [a.diff for a in report.attempts] != [a["diff"] for a in reference["attempts"]]
        or len(snapshots) != sum("targets" in e.data for e in events)
    ):
        raise RuntimeError("Instrumented v3 search differs from registration")
    pool = {}
    root = lookup(case)[1]
    files = {}
    for iteration, ranked in enumerate(snapshots, 1):
        for position, c in enumerate(ranked[:64], 1):
            path = c.unit.snippet.path
            if path not in files:
                files[path] = (root / path).read_text(encoding="utf-8")
            diff = search._render(files, c)
            if not diff:
                continue
            row = pool.setdefault(
                diff,
                {
                    "diff": diff,
                    "sha256": digest(diff),
                    "tried": any(a.diff == diff for a in report.attempts),
                    "rule": c.plan.rule,
                    "target": c.target,
                    "ranks": [],
                },
            )
            row["ranks"].append([iteration, position, c.score])
    for a in report.attempts:
        if a.diff not in pool:
            if a.rule != "combine-progress":
                raise RuntimeError("An attempted v3 plan is missing")
            pool[a.diff] = {
                "diff": a.diff,
                "sha256": digest(a.diff),
                "tried": True,
                "rule": a.rule,
                "target": a.target,
                "ranks": [],
            }
    print(case, "enumerated", len(pool), flush=True)
    return {"retrievals": len(snapshots), "candidates": list(pool.values())}


def inspect(job) -> dict:
    case, row, base = job
    with Workspace(lookup(case)[1]) as ws:
        try:
            receipt = apply_diff(ws.root, row["diff"])
            for path in receipt.paths:
                compile(ws.resolve(path).read_bytes(), path, "exec", dont_inherit=True)
        except (PatchError, SyntaxError, UnicodeError):
            return {"status": "invalid"}
        result = ws.run_pytest(timeout=TIMEOUT)
    correct = (
        set(base["baseline_failed"] + base["baseline_passed"]) == set(result.passed)
        and not result.failed
        and not result.timed_out
        and not result.skipped
        and result.returncode == 0
    )
    return {
        "status": "passed" if correct else "timeout" if result.timed_out else "failed",
        "passed": sorted(result.passed),
        "failed": sorted(result.failed),
        "skipped": sorted(result.skipped),
        "regressions": sorted(set(base["baseline_passed"]) - set(result.passed)),
        "returncode": result.returncode,
    }


def audit(workers: int, enumerate_only: bool = False, *, blind: bool = False) -> dict:
    frozen = verify_suite()
    main = json.loads((STORE / "v3.json").read_bytes())
    if any(main[k] != v for k, v in frozen.items()):
        raise RuntimeError("Study identity differs")
    public = main["versions"]["v3" if blind else "v2"]["runs"]
    ids = SPLITS["blind" if blind else "extension"]

    def observe(case):
        return (v3_candidates if blind else candidates_for)(case, public[case][FULL])

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = dict(zip(ids, pool.map(observe, ids), strict=True))
        jobs = [(i, r, public[i][FULL]) for i in ids for r in rows[i]["candidates"]]
        print(
            "Unique proposals",
            len(jobs),
            "including",
            sum(r["tried"] for _, r, _ in jobs),
            "previously attempted",
            flush=True,
        )
        if enumerate_only:
            for case, row in rows.items():
                print(case, len(row["candidates"]), sorted({c["rule"] for c in row["candidates"]}))
            return {}
        for (case, row, base), result in zip(jobs, pool.map(inspect, jobs), strict=True):
            if row["tried"]:
                attempt = next(a for a in base["attempts"] if a["diff"] == row["diff"])
                if (
                    attempt["passed"] != (result["status"] == "passed")
                    or sorted(attempt["failures"]) != result.get("failed", [])
                    or sorted(attempt["regressions"]) != result.get("regressions", [])
                ):
                    raise RuntimeError(f"Archived decision did not reproduce: {case}")
            row["result"] = result
    for case, batch in rows.items():
        for row in batch["candidates"]:
            if row["result"]["status"] == "passed":
                row["acceptance"] = verify((case, row["diff"]))
        print(
            case,
            len(batch["candidates"]),
            sum(c["result"]["status"] == "passed" for c in batch["candidates"]),
        )
    if frozen != verify_suite():
        raise RuntimeError("Study changed while auditing")
    return {**frozen, "source_sha256": main["source_sha256"], "runs": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4, choices=range(1, 9))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--enumerate-only", action="store_true")
    parser.add_argument(
        "--blind",
        action="store_true",
        help="Audit v3 on the post-freeze set instead of v2 on the old extension",
    )
    args = parser.parse_args()
    output = STORE / "blind_candidates.json" if args.blind else OUTPUT
    if sys.version_info[:2] != (3, 11):
        parser.error("Use Python 3.11 to compare with the primary archive")
    if args.check and args.enumerate_only:
        parser.error("The full rerun is required for --check")
    started = datetime.now(timezone.utc).isoformat()
    result = audit(args.workers, args.enumerate_only, blind=args.blind)
    if args.enumerate_only:
        return
    if args.check:
        if json.loads(output.read_bytes())["experiment"] != result:
            raise RuntimeError("Candidate experiment differs")
    else:
        data = {"generated_at": started, "python": platform.python_version(), "experiment": result}
        write(output, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
