"""Reproduce the QuixBugs Python collection-input experiment from a pinned checkout.

This optional experiment requires CPython 3.12 (the line limiter uses sys.monitoring).
Source files must already exist locally. No corrected program is used.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from backend.config import PROJECT, Settings
from backend.graph.runner import run_repair
from backend.graph.types import RunRequest
from scripts.structured_bridge import bridge

from .freeze import HERE, manifest, verify_suite
from .loopback_study import QWEN, WEIGHTS, consent
from .recording import TIMEOUT
from .run_swe_eval import _clean, write
from .structured_study import CODE
from .verify_patches import digest

COMMIT = "4257f44b0ff1181dedaedee6a447e133219fcebf"
FILES_SHA256 = "f06232bbb1d5e569aa7f31803dc14d855c24a4a6e3c0fee4cd13ac8cfeb56612"
METHODS = ("v2", "v3", "body")
PROTOCOL = PROJECT / "docs/TRANSFER_PROTOCOL.md"
ARCHIVE = HERE / "experiments/transfer.json"

# The original programs include nonterminating loops. Fail the affected test,
# keep the other tests and let the graph consume the result. Trace only production
# lines. This monitoring tool coexists with the solver's sys.settrace spectrum.
GUARD = r"""
import sys

@pytest.hookimpl(hookwrapper=True, trylast=True)
def pytest_runtest_call(item):
    monitor = sys.monitoring
    tool = 3
    budget = 1_000_000
    def visit(code, line):
        nonlocal budget
        if "/python_programs/" in code.co_filename.replace("\\", "/"):
            budget -= 1
            if budget < 0:
                raise RuntimeError("production line limit")
    monitor.use_tool_id(tool, "test budget")
    monitor.register_callback(tool, monitor.events.LINE, visit)
    monitor.set_events(tool, monitor.events.LINE)
    try:
        yield
    finally:
        monitor.set_events(tool, 0)
        monitor.register_callback(tool, monitor.events.LINE, None)
        monitor.free_tool_id(tool)
"""


def inputs(source: Path) -> dict[str, int]:
    tables = sorted((source / "json_testcases").glob("*.json"))
    counts = {}
    for path in tables:
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        if rows and all(any(isinstance(x, (str, list)) for x in args) for args, _ in rows):
            counts[path.stem] = len(rows)
    paths = [
        source / "conftest.py",
        source / "python_testcases/load_testdata.py",
        source / "LICENSE",
        *tables,
    ]
    for name in counts:
        paths.extend(
            (source / f"python_programs/{name}.py", source / f"python_testcases/test_{name}.py")
        )
    if (
        manifest(paths, source)["sha256"] != FILES_SHA256
        or len(counts) != 22
        or sum(counts.values()) != 168
    ):
        raise RuntimeError("QuixBugs source, tests or sample differs from the pinned checkout")
    return counts


def setup(source: Path, project: Path, name: str) -> str:
    paths = {
        f"python_programs/{name}.py": f"python_programs/{name}.py",
        f"json_testcases/{name}.json": f"json_testcases/{name}.json",
        f"tests/test_{name}.py": f"python_testcases/test_{name}.py",
        "tests/load_testdata.py": "python_testcases/load_testdata.py",
    }
    for target, relative in paths.items():
        out = project / target
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / relative, out)
    cfg = (source / "conftest.py").read_text(encoding="utf-8")
    write(project / "conftest.py", cfg + "\n" + GUARD)
    code = (project / f"python_programs/{name}.py").read_text(encoding="utf-8")
    descriptions = [
        n.value.value
        for n in ast.parse(code).body
        if isinstance(n, ast.Expr)
        and isinstance(n.value, ast.Constant)
        and isinstance(n.value.value, str)
    ]
    if len(descriptions) != 1:
        raise RuntimeError("Expected one repository-provided specification")
    return (
        "Fix the defect in the following Python algorithm. Preserve its interface.\n"
        + descriptions[0].strip()
    )


def identity() -> dict:
    return {
        **verify_suite(),
        "upstream_commit": COMMIT,
        "files_sha256": FILES_SHA256,
        "study_sha256": manifest([*CODE, Path(__file__).resolve(), PROTOCOL])["sha256"],
        "model": QWEN,
        "weights_sha256": WEIGHTS,
    }


def execute(source: Path, name: str, mode: str, folder: Path, port: int, key: str) -> dict:
    # Each arm starts from a fresh project, regardless of the previous outcome.
    with tempfile.TemporaryDirectory(prefix="repopilot-transfer-") as tmp:
        project = Path(tmp).resolve()
        issue = setup(source, project, name)
        events, calls, decisions = [], [], []
        model = mode == "body"
        request = RunRequest(
            path=str(project),
            issue=issue,
            engine="remote" if model else "local",
            version="v3" if model else mode,
            runner="langgraph",
            max_attempts=3,
            timeout=TIMEOUT,
            hitl=model,
        )

        def approve(n, diff):
            return consent(project, folder / "review", f"{mode}-{name}-{n}", diff, decisions)

        if model:
            with bridge(port, key, calls.append) as (url, token):
                settings = Settings(api_key=token, base_url=url, model=QWEN, trusted=(project,))
                report = run_repair(request, settings=settings, emit=events.append, approve=approve)
        else:
            report = run_repair(request, settings=Settings(trusted=(project,)), emit=events.append)
        if report.status == "error":
            raise RuntimeError(f"{name}/{mode}: {report.summary}")
        if model and not len(report.attempts) == len(calls) == len(decisions):
            raise RuntimeError("Incomplete model calls or review")
        return _clean(
            {
                "identity": identity(),
                "name": name,
                "mode": mode,
                "spec_sha256": digest(issue),
                "report": report.model_dump(),
                "calls": calls,
                "reviews": decisions,
                "checks": [
                    {"attempt": e.attempt, **e.data} for e in events if "returncode" in e.data
                ],
                "retrievals": [e.data["targets"] for e in events if "targets" in e.data],
            }
        )


def compact(row: dict, total: int) -> dict:
    report = row["report"]
    checks = row["checks"]
    start = checks[0]
    mode = row["mode"]
    if (
        report["strategy"] != "RepoPilot-Full"
        or report["runner"] != "langgraph"
        or report["version"] != ("v3" if mode == "body" else mode)
        or report["engine"] != ("remote" if mode == "body" else "local")
        or report["status"] not in {"failed", "passed", "clean", "rejected"}
        or start["timed_out"]
        or start["returncode"] not in {0, 1}
        or start["passed"] != report["baseline_passed"]
        or start["failed"] != report["baseline_failed"]
        or len(checks) != 1 + sum(a["syntax_ok"] for a in report["attempts"])
        or len(report["attempts"]) > 3
    ):
        raise RuntimeError("Unexpected run, baseline or missing check")
    ids = set(start["passed"] + start["failed"] + start["skipped"])
    if len(ids) != total or not all("::" in test for test in ids):
        raise RuntimeError("A test was omitted or failed at collection time")
    attempts = []
    for n, a in enumerate(report["attempts"], 1):
        digest_value = digest(a["diff"])
        step = {
            "sha256": digest_value,
            "rule": a["rule"],
            "target": a["target"],
            "applied": a["applied"],
            "compiled": a["syntax_ok"],
            "rolled_back": a["rolled_back"],
            "regressions": len(a["regressions"]),
            "passed": a["passed"],
            "timeout": a["detail"] == "pytest timeout",
            "failed": len(a["failures"]),
        }
        if a["number"] != n or (a["applied"] and not a["passed"] and not a["rolled_back"]):
            raise RuntimeError("Invalid patch accounting")
        if a["passed"]:
            tested = next(c for c in checks if c["attempt"] == n)
            if (
                tested["returncode"] != 0
                or tested["failed"]
                or tested["timed_out"]
                or set(tested["passed"]) != ids - set(start["skipped"])
                or set(tested["skipped"]) != set(start["skipped"])
            ):
                raise RuntimeError("Passing repair lost original tests")
        if mode == "body":
            review = row["reviews"][n - 1]
            call = row["calls"][n - 1]
            if review["sha256"] != digest_value or a["applied"] and review["status"] != "approve":
                raise RuntimeError("An executed patch was not reviewed")
            step["model"] = {
                "review": review["status"],
                "usage": call["usage"],
                "input_sha256": digest(json.dumps(call["input"], sort_keys=True)),
                "response_sha256": digest(call["response"]),
                "conversion": call["conversion"],
            }
        attempts.append(step)
    return {
        "spec_sha256": row["spec_sha256"],
        "baseline": {k: sorted(start[k]) for k in ("passed", "failed", "skipped")},
        "status": report["status"],
        "attempts": attempts,
        "pytest": len(checks),
        "retrievals": row["retrievals"],
    }


def summarize(rows: dict) -> dict:
    steps = [a for r in rows.values() for a in r["attempts"]]
    return {
        "total": len(rows),
        "passed": [k for k, r in rows.items() if r["status"] == "passed"],
        "clean": [k for k, r in rows.items() if r["status"] == "clean"],
        "first": sum(bool(r["attempts"] and r["attempts"][0]["passed"]) for r in rows.values()),
        "proposed": len(steps),
        "compiled": sum(s["compiled"] for s in steps),
        "rolled_back": sum(s["rolled_back"] for s in steps),
        "timeouts": sum(s["timeout"] for s in steps),
        "pytest": sum(r["pytest"] for r in rows.values()),
        "regressions": sum(any(a["regressions"] for a in r["attempts"]) for r in rows.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="QuixBugs checkout at " + COMMIT)
    parser.add_argument("--output", type=Path, default=PROJECT / ".local/transfer")
    parser.add_argument("--port", type=int, default=18413)
    parser.add_argument(
        "--model-file", type=Path, help="Run the separately reviewed model arm as well"
    )
    parser.add_argument(
        "--check", action="store_true", help="Compare deterministic arms against the archive"
    )
    parser.add_argument("--workers", type=int, choices=(1, 2), default=2)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sys.implementation.name != "cpython":
        parser.error("Use CPython 3.12 for the instrumented transfer study.")
    folder = args.output.resolve()
    source = args.source.resolve()
    counts = inputs(source)
    study = identity()
    initial = datetime.now(timezone.utc).isoformat()
    if args.baseline:
        from backend.sandbox import Workspace

        for name, total in counts.items():
            with tempfile.TemporaryDirectory(prefix="baseline-") as tmp:
                setup(source, Path(tmp), name)
                with Workspace(Path(tmp)) as ws:
                    result = ws.run_pytest(timeout=TIMEOUT)
                if result.timed_out or len(result.passed + result.failed + result.skipped) != total:
                    raise RuntimeError(name + "\n" + result.output[-900:])
                print(
                    name,
                    total,
                    len(result.passed),
                    len(result.failed),
                    len(result.skipped),
                    flush=True,
                )
        return
    key = ""
    if args.model_file:
        if args.check:
            parser.error(
                "Compare deterministic arms only. Use a fresh output directory for model work."
            )
        key = os.environ["REPOPILOT_LOOPBACK_KEY"]
        sha = hashlib.sha256()
        with args.model_file.open("rb") as file:
            while chunk := file.read(1 << 20):
                sha.update(chunk)
        if sha.hexdigest() != WEIGHTS:
            parser.error("Unexpected model weights")
    (folder / "review").mkdir(parents=True, exist_ok=True)
    arms = {}
    for mode in METHODS if args.model_file else METHODS[:2]:

        def job(name, method=mode):
            path = folder / f"{method}-{name}.json"
            if path.is_file() and not args.check:
                row = json.loads(path.read_bytes())
            else:
                row = execute(source, name, method, folder, args.port, key)
            if row["name"] != name or row["mode"] != method or row["identity"] != study:
                raise RuntimeError("Stale run")
            result = compact(row, counts[name])
            if not args.check:
                write(path, json.dumps(row, ensure_ascii=False, indent=2) + "\n")
            print(method, name, result["status"], len(result["attempts"]), flush=True)
            return result

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            runs = dict(zip(counts, pool.map(job, counts), strict=True))
        for name, r in runs.items():
            if arms and any(
                r[k] != arms["v2"]["runs"][name][k] for k in ("baseline", "spec_sha256")
            ):
                raise RuntimeError("Baseline or issue changed between arms")
        arms[mode] = {"runs": runs, "metrics": summarize(runs)}
        print(mode, arms[mode]["metrics"], flush=True)
    if inputs(source) != counts or identity() != study:
        raise RuntimeError("External study inputs changed")
    if args.check:
        archive = json.loads(ARCHIVE.read_bytes())
        if archive["identity"] != study or any(
            arm != archive["arms"][k] for k, arm in arms.items()
        ):
            raise RuntimeError("Transfer result differs from archive")
    else:
        data = {"identity": study, "at": initial, "python": platform.python_version(), "arms": arms}
        write(folder / "results.json", json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
