"""Run every fix on disk. A failed evaluation never overwrites published evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from importlib.metadata import version as package_version
from pathlib import Path

from backend.config import PROJECT, Settings
from backend.graph.runner import run_repair
from backend.graph.types import STRATEGIES, Event, RunRequest

from .catalog import REPOS, catalog
from .metrics import summarize
from .report import render


def sanitize(text: str) -> str:
    """Normalize machine-specific paths and object addresses in public evidence."""
    text = re.sub(
        r"(?i)(?:\.\.[\\/]){2,}(?:[^\\/\n\"<>:]+[\\/])*?lib[\\/]asyncio[\\/]",
        "<stdlib>/asyncio/",
        text,
    )
    text = re.sub(r"(?i)[a-z]:[\\/][^\n\"<>|]*?[\\/](?=[^\\/\s]+\.py\b)", "<local>/", text)
    text = re.sub(r"/(?:home|Users|tmp|opt|usr)/[^\"'\n]+?/(?=[^/\s]+\.py\b)", "<local>/", text)
    text = re.sub(r"0x[0-9a-fA-F]{7,}", "0x…", text)
    for path in (PROJECT, Path.home(), Path(tempfile.gettempdir())):
        text = text.replace(str(path), "<local>").replace(path.as_posix(), "<local>")
    return text


def _clean(value):
    if isinstance(value, str):
        return sanitize(value)
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    return value


def _one(job: tuple[str, str, str]) -> tuple[dict, list[dict]]:
    version, case_id, strategy = job
    events: list[Event] = []
    request = RunRequest(
        case_id=case_id,
        engine="local",
        runner="langgraph",
        strategy=strategy,
        version=version,
        timeout=30,
    )
    report = run_repair(request, settings=Settings(), emit=events.append)
    if (
        report.status not in {"passed", "failed"}
        or not report.baseline_failed
        or not report.baseline_passed
    ):
        raise RuntimeError(f"{job} invalid baseline or infrastructure failure: {report.summary}")
    if any(e.data.get("timed_out") for e in events):
        raise RuntimeError(f"{job} pytest timed out")
    replay = [e.model_dump() for e in events] if strategy == STRATEGIES[-1] else []
    return _clean(report.model_dump()), _clean(replay)


def fingerprint() -> str:
    digest = hashlib.sha256()
    for path in sorted(REPOS.rglob("*")):
        if path.is_file() and (path.suffix == ".py" or path.name == "case.json"):
            digest.update(path.relative_to(REPOS).as_posix().encode() + b"\0")
            digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def evaluate(versions: list[str], workers: int) -> tuple[dict, dict]:
    cases = [c.model_dump() for c, _ in catalog().values()]
    if not cases:
        raise RuntimeError("No fixtures found")
    sha = fingerprint()
    env = {
        "Python": platform.python_version(),
        "pytest": package_version("pytest"),
        "LangGraph": package_version("langgraph"),
        "OS": platform.system(),
    }
    result = {
        "schema": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_sha256": sha,
        "environment": env,
        "cases": cases,
        "versions": {},
    }
    replays = {}
    baselines = {}
    for version in versions:
        jobs = [(version, c["id"], s) for c in cases for s in STRATEGIES]
        runs = {c["id"]: {} for c in cases}
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for job, (report, events) in zip(jobs, pool.map(_one, jobs), strict=True):
                _, case_id, strategy = job
                runs[case_id][strategy] = report
                baseline = (sorted(report["baseline_passed"]), sorted(report["baseline_failed"]))
                if baselines.setdefault(case_id, baseline) != baseline:
                    raise RuntimeError(f"Inconsistent test results in case {case_id}")
                if events:
                    replays.setdefault(case_id, {})[version] = events
                print(*job, report["status"], len(report["attempts"]), flush=True)
        metrics = summarize(runs)
        result["versions"][version] = {"metrics": metrics, "runs": runs}
        print(json.dumps(metrics, indent=2), flush=True)
    if sha != fingerprint():
        raise RuntimeError("The fixture corpus changed during evaluation")
    return result, replays


def write(path: Path, payload: str) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", delete=False, dir=path.parent
    ) as tmp:
        tmp.write(payload)
    os.replace(tmp.name, path)


def save(result: dict, replays: dict, output: Path) -> None:
    public = output / "frontend/public/data"
    payload = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    report = render(result)
    write(output / "backend/benchmark/results.json", payload)
    write(output / "docs/SWE_BENCH_REPORT.md", report)
    write(public / "results.json", json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    write(public / "cases.json", json.dumps(result["cases"], ensure_ascii=False, indent=2))
    for case in result["cases"]:
        traces = replays[case["id"]]
        for version, events in traces.items():
            folder = "runs" if version == next(reversed(traces)) else f"runs-{version}"
            replay = {"case": case, "events": events}
            write(
                public / folder / (case["id"] + ".json"),
                json.dumps(replay, ensure_ascii=False, separators=(",", ":")),
            )


def check(result: dict, reference: dict) -> None:
    """Validate deterministic repair decisions, not clocks or traceback formatting."""
    if result["source_sha256"] != reference["source_sha256"]:
        raise RuntimeError("Fixture corpus differs from published evidence")
    for version, exp in result["versions"].items():
        expected = reference["versions"][version]
        for case_id, outcomes in exp["runs"].items():
            for strategy, actual in outcomes.items():
                original = expected["runs"][case_id][strategy]
                location = f"{version}/{case_id}/{strategy}"
                for key in (
                    "status",
                    "baseline_failed",
                    "baseline_passed",
                    "diff",
                    "context_tokens",
                    "full_tokens",
                ):
                    if original[key] != actual[key]:
                        raise RuntimeError(f"{location}: {key} changed")
                for key in ("target", "rule", "diff", "syntax_ok", "passed", "regressions"):
                    if [a[key] for a in actual["attempts"]] != [
                        a[key] for a in original["attempts"]
                    ]:
                        raise RuntimeError(f"{location}: attempted {key} changed")
        if exp["metrics"] != expected["metrics"]:
            raise RuntimeError(f"{version} aggregate mismatch")
    print("All repair outcomes match the published experiment.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", choices=("v1", "v2", "both"), default="both")
    parser.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 1))
    parser.add_argument(
        "--check", action="store_true", help="Reproduce outcomes without writing files"
    )
    parser.add_argument("--output", type=Path, help="Alternative root for a fresh run")
    args = parser.parse_args()
    if not 1 <= args.workers <= 12:
        parser.error("workers should be between 1 and 12")
    versions = ["v1", "v2"] if args.version == "both" else [args.version]
    if args.output is None:
        # Single-version experiments must never replace a published comparison.
        args.output = (
            PROJECT if args.check or args.version == "both" else PROJECT / ".local" / args.version
        )
    elif not args.check and args.version != "both" and args.output.resolve() == PROJECT:
        parser.error("Use a separate output directory for single-version experiments.")
    result, replays = evaluate(versions, args.workers)
    if args.check:
        reference = json.loads((args.output / "backend/benchmark/results.json").read_bytes())
        check(result, reference)
    else:
        save(result, replays, args.output)


if __name__ == "__main__":
    if sys.stdout.encoding != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    main()
