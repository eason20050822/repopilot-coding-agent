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
from backend.graph.types import STRATEGIES, Attempt, Event, Report, RunRequest

from .catalog import BLIND, REPOS, available, catalog
from .localization import score
from .metrics import summarize
from .report import render


def sanitize(text: str) -> str:
    """Normalize machine-specific paths and object addresses in public evidence."""
    # The bounded tail of pytest output can start halfway through a stdlib path.
    text = re.sub(
        r"""(?im)^[^\n:'"<>]{0,512}?[\\/]lib[\\/]asyncio[\\/](?=[\w.]+\.py:\d+)""",
        "<stdlib>/asyncio/",
        text,
    )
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


def fingerprint(*, extended: bool = False) -> str:
    digest = hashlib.sha256()
    for root in (REPOS, BLIND) if extended else (REPOS,):
        for path in sorted(root.rglob("*"), key=lambda p: p.as_posix().casefold()):
            if path.is_file() and (path.suffix == ".py" or path.name == "case.json"):
                digest.update(path.relative_to(root).as_posix().encode() + b"\0")
                digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def evaluate(versions: list[str], workers: int, *, extended: bool = False) -> tuple[dict, dict]:
    cases = [c.model_dump() for c, _ in (available() if extended else catalog()).values()]
    if not cases:
        raise RuntimeError("No fixtures found")
    sha = fingerprint(extended=extended)
    env = {
        "Python": platform.python_version(),
        "pytest": package_version("pytest"),
        "LangGraph": package_version("langgraph"),
        "OS": platform.system(),
    }
    result = {
        "schema": 3 if extended else 1,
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
    if sha != fingerprint(extended=extended):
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
    locations = score(result, replays)
    report = render(
        result, controls_path=output / "backend/benchmark/controls.json", locations=locations
    )
    write(output / "backend/benchmark/results.json", payload)
    write(output / "docs/SWE_BENCH_REPORT.md", report)
    write(public / "results.json", json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    write(
        public / "localization.json",
        json.dumps(locations, ensure_ascii=False, separators=(",", ":")),
    )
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


# Test logs, reflections and the human-readable summary can vary by platform.
# New structured fields enter the comparison by default.
_REPORT_FIELDS = Report.model_fields.keys() - {"attempts", "duration_ms", "summary", "export_diff"}
_ATTEMPT_FIELDS = Attempt.model_fields.keys() - {"detail", "reflection"}


def _compare(actual: dict, expected: dict, fields: set[str], location: str) -> None:
    for key in sorted(fields):
        if key not in actual or key not in expected:
            raise RuntimeError(f"{location}: missing {key}")
        # Equality alone treats a JSON boolean as an integer.
        if type(actual[key]) is not type(expected[key]) or actual[key] != expected[key]:
            raise RuntimeError(f"{location}: {key} changed")


def check(result: dict, reference: dict, *, versions: list[str] | None = None) -> None:
    """Require the full requested matrix and compare each deterministic decision."""
    if result["schema"] != reference["schema"]:
        raise RuntimeError("Benchmark schema changed")
    if result["source_sha256"] != reference["source_sha256"]:
        raise RuntimeError("Fixture corpus differs from published evidence")
    cases = {case["id"] for case in result["cases"]}
    if not cases or len(cases) != len(result["cases"]) or result["cases"] != reference["cases"]:
        raise RuntimeError("Case manifest differs from published evidence")
    selected = set(reference["versions"] if versions is None else versions)
    valid = {"v1", "v2", "v3"} if result["schema"] == 3 else {"v1", "v2"}
    if (
        not selected
        or selected != result["versions"].keys()
        or not selected <= reference["versions"].keys() <= valid
    ):
        raise RuntimeError("Evaluation versions differ from the requested comparison")
    for version, exp in result["versions"].items():
        expected = reference["versions"][version]
        if exp["runs"].keys() != cases or expected["runs"].keys() != cases:
            raise RuntimeError(f"{version}: case set differs from manifest")
        for case_id, outcomes in exp["runs"].items():
            originals = expected["runs"][case_id]
            if outcomes.keys() != set(STRATEGIES) or originals.keys() != set(STRATEGIES):
                raise RuntimeError(f"{version}/{case_id}: strategy set changed")
            for strategy, actual in outcomes.items():
                original = originals[strategy]
                location = f"{version}/{case_id}/{strategy}"
                _compare(actual, original, _REPORT_FIELDS, location)
                if "export_diff" in actual or "export_diff" in original:
                    raise RuntimeError(f"{location}: unexpected local worktree export")
                attempts = actual.get("attempts")
                saved = original.get("attempts")
                if not isinstance(attempts, list) or not isinstance(saved, list):
                    raise RuntimeError(f"{location}: missing attempt list")
                if len(attempts) != len(saved):
                    raise RuntimeError(f"{location}: attempt count changed")
                for number, attempt in enumerate(attempts, 1):
                    step = f"{location}/attempt {number}"
                    _compare(attempt, saved[number - 1], _ATTEMPT_FIELDS, step)
                    if attempt["number"] != number:
                        raise RuntimeError(f"{step}: nonconsecutive number")
        if exp["metrics"] != expected["metrics"] or exp["metrics"] != summarize(exp["runs"]):
            raise RuntimeError(f"{version} aggregate mismatch")
    print("All repair outcomes match the published experiment.")


def reference_dir(output: Path | None) -> Path:
    """Explicit paths always win. Never edit a recorded outcome during comparison."""
    if output is not None:
        return output / "backend/benchmark"
    default = PROJECT / "backend/benchmark"
    runtime = default / "references" / f"{sys.version_info.major}.{sys.version_info.minor}"
    return runtime if runtime.is_dir() else default


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--version",
        choices=("v1", "v2", "both", "v3", "all"),
        default="all",
        help="all (default): v1/v2/v3, both: historical v1/v2, v3: latest only",
    )
    parser.add_argument("--workers", type=int, default=min(6, os.cpu_count() or 1))
    parser.add_argument(
        "--check", action="store_true", help="Reproduce outcomes without writing files"
    )
    parser.add_argument("--output", type=Path, help="Alternative root for a fresh run")
    args = parser.parse_args()
    if not 1 <= args.workers <= 12:
        parser.error("workers should be between 1 and 12")
    if args.version in {"v3", "all"}:
        from .generalization import run

        run(args.version, args.workers, args.check, args.output)
        return
    versions = ["v1", "v2"] if args.version == "both" else [args.version]
    if args.check:
        path = reference_dir(args.output) / "results.json"
        print(f"Read-only comparison against {path}", flush=True)
        reference = json.loads(path.read_bytes())
        result, replays = evaluate(versions, args.workers)
        check(result, reference, versions=versions)
        locations = path.with_name("localization.json")
        if not locations.is_file():
            locations = (args.output or PROJECT) / "frontend/public/data/localization.json"
        recorded = json.loads(locations.read_bytes())
        recorded["versions"] = {v: recorded["versions"][v] for v in versions}
        if score(result, replays) != recorded:
            raise RuntimeError("Recorded localization rankings changed")
        print("All recorded localization rankings match.")
        return
    if args.output is None:
        # Single-version experiments must never replace a published comparison.
        args.output = PROJECT if args.version == "both" else PROJECT / ".local" / args.version
    elif args.version != "both" and args.output.resolve() == PROJECT:
        parser.error("Use a separate output directory for single-version experiments.")
    result, replays = evaluate(versions, args.workers)
    save(result, replays, args.output)


if __name__ == "__main__":
    if sys.stdout.encoding != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    main()
