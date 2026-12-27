"""Test approved QuixBugs winners again with fresh, post-study property checks.

Input records are private and must come from the reviewed transfer run. This
module does not call the model, fetch code, or change the registered scores.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from backend.config import PROJECT
from backend.sandbox import Workspace
from backend.sandbox.patch import apply_diff

from . import transfer
from .recording import TIMEOUT
from .run_swe_eval import write
from .verify_patches import digest

CHECKS = Path(__file__).with_name("transfer_checks.py")
OUTPUT = transfer.ARCHIVE.with_name("transfer_acceptance.json")
EXTRA = "tests/test_transfer_properties.py"
TEST_ID = EXTRA + "::test_independent_property"


def extra_source(name: str) -> str:
    if not name.isidentifier():
        raise ValueError("Expected a Python program name")
    return (
        CHECKS.read_text(encoding="utf-8").rstrip()
        + "\n\n\ndef test_independent_property():\n"
        + f"    from python_programs.{name} import {name} as observed\n"
        + f"    check_{name}(observed)\n"
    )


def winners(study: dict) -> dict[tuple[str, str], list[str]]:
    jobs = {}
    for method in transfer.METHODS:
        for name, info in study["arms"][method]["runs"].items():
            if info["status"] == "passed":
                last = info["attempts"][-1]
                if not last["passed"] or not last["compiled"]:
                    raise RuntimeError("Missing successful diff")
                if method == "body" and last["model"]["review"] != "approve":
                    raise RuntimeError("Unreviewed proposal")
                jobs.setdefault((name, last["sha256"]), []).append(method)
    return jobs


def verify_result(result, baseline: dict, patched: bool) -> bool:
    active = set(baseline["passed"] + baseline["failed"])
    if (
        result.timed_out
        or result.returncode != int(bool(result.failed))
        or sorted(result.skipped) != baseline["skipped"]
        or set(result.passed + result.failed) != active | {TEST_ID}
        or set(result.failed) - {TEST_ID} != (set() if patched else set(baseline["failed"]))
    ):
        raise RuntimeError(
            "External suite changed during extra verification: " + result.output[-600:]
        )
    return TEST_ID in result.passed


def evaluate(source: Path, records: Path) -> dict:
    counts = transfer.inputs(source)
    study = json.loads(transfer.ARCHIVE.read_bytes())
    if study["identity"] != transfer.identity():
        raise RuntimeError("Transfer protocol mismatch")
    rows = []
    for (name, sha), methods in winners(study).items():
        for mode in methods:
            info = study["arms"][mode]["runs"][name]
            record = json.loads((records / f"{mode}-{name}.json").read_bytes())
            patch = record["report"]["diff"]
            if (
                record["identity"] != study["identity"]
                or record["name"] != name
                or record["mode"] != mode
                or transfer.compact(record, counts[name]) != info
                or not patch
                or digest(patch) != sha
            ):
                raise RuntimeError(f"Unverified winner {mode}/{name}")
        test = extra_source(name)
        with tempfile.TemporaryDirectory(prefix="transfer-check-") as tmp:
            root = Path(tmp).resolve()
            issue = transfer.setup(source, root, name)
            if digest(issue) != info["spec_sha256"]:
                raise RuntimeError("Unexpected project description")
            write(root / EXTRA, test)
            with Workspace(root) as ws:
                base = verify_result(ws.run_pytest(timeout=TIMEOUT), info["baseline"], False)
                apply_diff(ws.root, patch)
                run = ws.run_pytest(timeout=TIMEOUT)
                success = verify_result(run, info["baseline"], True)
        rows.append(
            {
                "name": name,
                "methods": methods,
                "sha256": sha,
                "extra_sha256": digest(test),
                "passed_before": base,
                "passed_after": success,
                "line_limit_after": not success
                and "RuntimeError: production line limit" in run.output,
            }
        )
        print(name, methods, base, success, flush=True)
        if not success:
            print(run.output[-650:], flush=True)
    if counts != transfer.inputs(source) or study["identity"] != transfer.identity():
        raise RuntimeError("Source changed")
    return {"identity": study["identity"], "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--records", type=Path, default=PROJECT / ".local/transfer")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sys.implementation.name != "cpython":
        parser.error("Use CPython 3.12")
    results = evaluate(args.source.resolve(), args.records.resolve())
    if args.check:
        if results != json.loads(OUTPUT.read_bytes()):
            raise RuntimeError("Property checks differ from archive")
    else:
        write(OUTPUT, json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
