"""Re-execute published v4 proposals only in an explicitly trusted test environment.

Normal report generation never calls this module. This optional replay actually
runs archived code. It never launches a model, edits the records, or scores
new proposals. Review both the project and the approved patches before use.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend.benchmark import transfer
from backend.benchmark.v4_acceptance import accept
from backend.benchmark.v4_harness import VERSIONS, project
from backend.benchmark.v4_lock import OUTPUT
from backend.benchmark.v4_results import PROTOCOL_COMMIT
from backend.benchmark.v4_verify import audit
from backend.config import PROJECT
from backend.harness_v4.edits import translate
from backend.harness_v4.execution import SECONDS, check, production_files, run_proposal

STATUS = ("passed", "failed", "skipped", "returncode", "timed_out")
DECISION = (
    "applied",
    "compiled",
    "passed",
    "review",
    "duplicate",
    "fixed",
    "regressions",
    "rolled_back",
)


def verified(content: bytes, reviewed: str) -> dict:
    if hashlib.sha256(content).hexdigest() != reviewed:
        raise ValueError("Archive differs from the reviewed bytes")
    study = json.loads(content)
    if study["identity"]["protocol_commit"] != PROTOCOL_COMMIT:
        raise ValueError("Expected the registered v4 protocol")
    audit(study)
    return study


def same_test(expected: dict | None, actual: dict | None) -> bool:
    """Do not compare wall time, object addresses, paths or traceback wording."""
    if expected is None or actual is None:
        return expected is actual
    return all(expected[key] == actual[key] for key in STATUS)


def replay(group: str, source: Path, name: str, row: dict) -> tuple[int, int, int]:
    with project(group, source, name) as (issue, ws):
        if row["issue"] != issue or production_files(ws.root) != row["files"]:
            raise ValueError(f"Different original input for {name}")
        if not same_test(row["baseline"], check(ws.run_pytest(timeout=SECONDS))):
            raise ValueError(f"Different baseline for {name}")
    executed = 0
    for i, turn in enumerate(row["turns"]):
        # Use only the original answer and immutable production snapshot.
        candidate = translate(turn["reply"], row["files"])
        if turn["proposal"]["sha256"] != candidate["sha256"]:
            raise ValueError(f"Different patch for {name}, turn {i + 1}")
        with project(group, source, name) as (_, ws):
            actual = run_proposal(ws, row, candidate, turn["review"], row["turns"][:i])
        if any(actual[k] != turn[k] for k in DECISION) or not same_test(
            turn["test"], actual["test"]
        ):
            raise ValueError(f"Different outcome for {name}, turn {i + 1}")
        executed += int(actual["test"] is not None)
    if accept(group, name, source, row) != row["extra"]:
        raise ValueError(f"Different independent acceptance for {name}")
    return len(row["turns"]), executed, int(row["extra"] is not None)


def main() -> None:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--group", required=True, choices=VERSIONS)
    cli.add_argument("--reviewed-sha256", required=True, help="Digest of the archive you reviewed")
    cli.add_argument("--source", type=Path, default=PROJECT / ".local/v3/public-source")
    cli.add_argument("--workers", type=int, choices=range(1, 7), default=2)
    args = cli.parse_args()
    if sys.implementation.name != "cpython" or sys.version_info[:2] != VERSIONS[args.group]:
        cli.error(f"Use CPython {VERSIONS[args.group]} for this cohort")
    source = args.source.resolve()
    study = verified(OUTPUT.read_bytes(), args.reviewed_sha256)
    rows = study["cohorts"][args.group]["runs"]
    if args.group == "quixbugs" and list(transfer.inputs(source)) != list(rows):
        raise ValueError("Unexpected public input set")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pairs = list(pool.map(lambda k: replay(args.group, source, k, rows[k]), rows))
    counts = dict(
        zip(
            ("answers", "tested_patches", "extra_suites"),
            map(sum, zip(*pairs, strict=True)),
            strict=True,
        )
    )
    print(json.dumps({"group": args.group, "baselines": len(rows), **counts, "all_matched": True}))


if __name__ == "__main__":
    main()
