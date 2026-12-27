"""Run and audit the pre-registered v3 comparison without touching v1/v2 archives."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from backend.config import PROJECT
from backend.graph.types import STRATEGIES, Report

from .catalog import available, catalog
from .freeze import verify_suite
from .localization import score
from .metrics import summarize
from .recording import evaluate
from .run_swe_eval import check, write

PRIMARY = Path("backend/benchmark/experiments")
PUBLIC = Path("frontend/public/data/v3")
VERSIONS = ("v1", "v2", "v3")
SPLITS = {
    "foundation": [f"{n:03d}" for n in range(1, 26)],
    "extension": [f"{n:03d}" for n in range(26, 41)],
    "blind": [f"{n:03d}" for n in range(41, 71)],
}


def validate_design() -> None:
    manifest = available()
    if (
        list(manifest) != sum(SPLITS.values(), [])
        or list(catalog()) != SPLITS["foundation"] + SPLITS["extension"]
    ):
        raise ValueError("Case ids differ from the pre-registered study")
    categories = ("boundary", "state", "async", "parsing", "regression")
    if [manifest[i][0].category for i in SPLITS["blind"]] != [
        category for _ in range(3) for category in categories for _ in range(2)
    ]:
        raise ValueError("The blind sample is not balanced as registered")


def split_metrics(result: dict) -> dict:
    slices = {
        **SPLITS,
        "development": SPLITS["foundation"] + SPLITS["extension"],
        "local": SPLITS["blind"][::2],
        "combined": SPLITS["blind"][1::2],
    }
    return {
        group: {
            version: summarize({key: experiment["runs"][key] for key in ids})
            for version, experiment in result["versions"].items()
        }
        for group, ids in slices.items()
    }


def audit(result: dict, replays: dict) -> dict:
    """Account for every proposal, test subprocess and retrieval in full runs."""
    by_version = {}
    baselines = {}
    for version, experiment in result["versions"].items():
        counters = Counter()
        for case, records in experiment["runs"].items():
            if records.keys() != set(STRATEGIES):
                raise ValueError(f"{version}/{case} incomplete comparison")
            for strategy, raw in records.items():
                report = Report.model_validate(raw)
                identity = (report.runner, report.engine, report.version, report.strategy)
                if identity != ("langgraph", "local", version, strategy):
                    raise ValueError(f"Invalid execution mode: {identity}")
                baseline = (
                    sorted(report.baseline_passed),
                    sorted(report.baseline_failed),
                    report.full_tokens,
                )
                if (
                    not baseline[0]
                    or not baseline[1]
                    or baselines.setdefault(case, baseline) != baseline
                ):
                    raise ValueError(f"{case}: inconsistent pytest baseline")
                if len(report.attempts) > (3 if strategy == STRATEGIES[-1] else 1):
                    raise ValueError("Attempt budget exceeded")
                if report.status not in {"passed", "failed"}:
                    raise ValueError(f"{case}: infrastructure error")
                for n, attempt in enumerate(report.attempts, 1):
                    if n != attempt.number or not attempt.diff:
                        raise ValueError("Missing or out-of-order patch")
                    if attempt.rolled_back != (attempt.applied and not attempt.passed):
                        raise ValueError("Unaccounted worktree mutation")
                    if attempt.passed != (report.status == "passed" and n == len(report.attempts)):
                        raise ValueError("Inconsistent patch verdict")
                    if attempt.passed and (
                        not attempt.applied
                        or not attempt.syntax_ok
                        or attempt.regressions
                        or attempt.failures
                    ):
                        raise ValueError("Incomplete verification")
                if (report.status == "passed") != bool(report.diff):
                    raise ValueError("Unverified export")
                if report.diff and (not report.attempts or report.diff != report.attempts[-1].diff):
                    raise ValueError("Wrong winning patch")
                counters["runs"] += 1
                counters["proposals"] += len(report.attempts)
                counters["rollbacks"] += sum(a.rolled_back for a in report.attempts)
                counters["validation_timeouts"] += sum(
                    a.detail == "pytest timeout" for a in report.attempts
                )
                counters["pytest"] += 1 + sum(a.syntax_ok for a in report.attempts)
            full = records[STRATEGIES[-1]]
            events = replays[case][version]
            if events[-1]["data"].get("report") != full:
                raise ValueError("Full replay is not the reported run")
            attempts = full["attempts"]
            checks = [r["data"] for r in events if "returncode" in r["data"]]
            if len(checks) != 1 + sum(a["syntax_ok"] for a in attempts):
                raise ValueError(f"{version}/{case}: unaccounted pytest calls")
            if checks[0]["timed_out"] or checks[0]["skipped"]:
                raise ValueError(f"{version}/{case}: incomplete baseline or timeout")
            if [c["timed_out"] for c in checks[1:]] != [
                a["detail"] == "pytest timeout" for a in attempts if a["syntax_ok"]
            ]:
                raise ValueError("Validation timeout does not match the patch outcome")
            counters["full_timeouts"] += sum(c["timed_out"] for c in checks[1:])
            searches = [e for e in events if "targets" in e["data"]]
            if not 1 <= len(searches) <= 3:
                raise ValueError("Retrieval budget exceeded")
            counters["full_searches"] += len(searches)
            counters["full_pytest"] += len(checks)
        by_version[version] = dict(counters)
    return by_version


def record(path: Path, payload, *, compact: bool = True) -> None:
    if compact:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    write(path, text)


def save(output: Path, result: dict, replays: dict, locations: dict) -> None:
    public = output / PUBLIC
    for case in result["cases"]:
        for version, events in replays[case["id"]].items():
            record(
                public / f"runs-{version}" / (case["id"] + ".json"),
                {"case": case, "events": events},
            )
    record(public / "cases.json", result["cases"])
    record(public / "localization.json", locations)
    record(public / "results.json", result)
    record(output / PRIMARY / "v3.json", result, compact=False)


def reference(output: Path | None) -> tuple[Path, Path]:
    root = output or PROJECT
    data = root / PRIMARY
    extra = data / f"{sys.version_info.major}.{sys.version_info.minor}"
    if not output and (extra / "v3.json").is_file():
        return extra / "v3.json", extra / "localization.json"
    return data / "v3.json", root / PUBLIC / "localization.json"


def run(version: str, workers: int, readonly: bool, output: Path | None) -> None:
    frozen = verify_suite()
    validate_design()
    versions = list(VERSIONS) if version == "all" else ["v3"]
    if not readonly and version != "all" and output and output.resolve() == PROJECT:
        raise ValueError("A single-version experiment requires a separate directory")
    result, replays = evaluate(versions, workers)
    if verify_suite() != frozen:
        raise RuntimeError("Study inputs changed during evaluation")
    result.update(frozen)
    result.update(splits=SPLITS, split_metrics=split_metrics(result), audit=audit(result, replays))
    locations = score(result, replays)
    print("Post-freeze split", json.dumps(result["split_metrics"]["blind"], indent=2))
    print("Accounting", result["audit"])
    if not readonly:
        root = output or (PROJECT if version == "all" else PROJECT / ".local/latest")
        save(root, result, replays, locations)
        return
    path, ranks = reference(output)
    expected = json.loads(path.read_bytes())
    check(result, expected, versions=versions)
    if (
        any(result[k] != expected[k] for k in (*frozen, "splits"))
        or expected["split_metrics"] != split_metrics(expected)
        or result["audit"] != {v: expected["audit"][v] for v in versions}
    ):
        raise RuntimeError("Frozen identities, split metrics or test accounting differ")
    stored = json.loads(ranks.read_bytes())
    stored["versions"] = {v: stored["versions"][v] for v in versions}
    if locations != stored:
        raise RuntimeError("Held-out localization decisions differ")
    print("All split metrics, test counts and localization decisions match.")
