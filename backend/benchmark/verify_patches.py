"""Replay archived winners with extra tests written after the primary experiment.

The solver and primary fixtures never see these files. Test each distinct
(case, diff) only once even when several strategies produced the same patch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend.sandbox import TestResult, Workspace
from backend.sandbox.patch import apply_diff

from .catalog import lookup
from .run_swe_eval import fingerprint, write

HERE = Path(__file__).parent
EXTRA = "test_extra_acceptance.py"
OUTPUT = HERE / "acceptance.json"


def winners(result: dict) -> dict[tuple[str, str], list[str]]:
    jobs: dict[tuple[str, str], list[str]] = {}
    for version, experiment in result["versions"].items():
        for case_id, records in experiment["runs"].items():
            for strategy, report in records.items():
                if report["status"] == "passed":
                    diff = report["diff"]
                    if not diff or report["attempts"][-1]["diff"] != diff:
                        raise ValueError(f"{case_id} has no matching verified patch")
                    jobs.setdefault((case_id, diff), []).append(f"{version}/{strategy}")
    return jobs


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def observed(tests: TestResult, case_id: str) -> set[str]:
    executed = set(tests.passed + tests.failed)
    if tests.timed_out or tests.returncode not in (0, 1) or tests.skipped:
        raise RuntimeError(f"{case_id} invalid verification run")
    if not executed or any("::" not in test for test in executed):
        raise RuntimeError(f"{case_id} incomplete collection")
    return executed


def verify(job: tuple[str, str]) -> dict:
    case_id, diff = job
    _, source = lookup(case_id)
    extra = (HERE / "acceptance" / f"test_{case_id}.py").read_text(encoding="utf-8")
    with Workspace(source) as ws:
        with (ws.root / EXTRA).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(extra)
        baseline = ws.run_pytest(timeout=30)
        expected = observed(baseline, case_id)
        added = {test for test in expected if test.startswith(EXTRA + "::")}
        if not added or not set(baseline.failed) - added:
            raise RuntimeError(f"{case_id} missing extra tests or original failure")
        apply_diff(ws.root, diff)
        patched = ws.run_pytest(timeout=30)
        if observed(patched, case_id) != expected:
            raise RuntimeError(f"{case_id} collected different tests after patch")
        if set(patched.failed) - added:
            raise RuntimeError(f"{case_id} archived patch failed the original suite")
        return {
            "case_id": case_id,
            "diff_sha256": digest(diff),
            "extra_sha256": digest(extra),
            "original_count": len(expected - added),
            "additional": sorted(added),
            "failed_before": sorted(set(baseline.failed) & added),
            "failed_after": sorted(set(patched.failed) & added),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare without writing")
    args = parser.parse_args()
    result = json.loads((HERE / "results.json").read_bytes())
    if result["source_sha256"] != fingerprint():
        raise RuntimeError("Fixture corpus differs from the original experiment")
    jobs = winners(result)
    if not jobs:
        raise RuntimeError("No archived repairs to evaluate")
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = [
            {**row, "runs": jobs[key]}
            for key, row in zip(jobs, pool.map(verify, jobs), strict=True)
        ]
    audit = {
        "source_sha256": result["source_sha256"],
        "passed": sum(not row["failed_after"] for row in rows),
        "patches": len(rows),
        "extra_tests": sum(len(row["additional"]) for row in rows),
        "failed_before": sum(len(row["failed_before"]) for row in rows),
        "failed_after": sum(len(row["failed_after"]) for row in rows),
        "details": rows,
    }
    print(json.dumps({k: v for k, v in audit.items() if k != "details"}, indent=2))
    if args.check:
        if audit != json.loads(OUTPUT.read_bytes()):
            raise RuntimeError("Supplementary verification differs from the archive")
    else:
        write(OUTPUT, json.dumps(audit, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
