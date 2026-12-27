"""Test two Chinese reports per case, differing only by the original entry point.

The reports were written from case.json alone. No reference locations, test
bodies or benchmark answers are used to produce the prompts. The original
English matrix is used only to verify pytest baselines and report paired counts.
"""

from __future__ import annotations

import argparse
import json
import platform
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from backend.config import Settings
from backend.graph.runner import run_repair
from backend.graph.types import RunRequest

from .catalog import catalog
from .controls import project
from .metrics import aggregate
from .run_swe_eval import fingerprint, reference_dir, write

HERE = Path(__file__).parent
# Prefer functions or methods to class names such as UnicodeDecodeError.
_ENTRY = re.compile(r"\b(?:[A-Z][a-zA-Z0-9]+\.[a-z_]\w*|[a-z]+(?:_[a-z0-9]+)+)\b")
_CLASS = re.compile(r"\b[A-Z][a-z]+[A-Z][a-zA-Z]+\b")


def tickets() -> dict[str, dict[str, str]]:
    originals = {k: c.issue for k, (c, _) in catalog().items()}
    texts: dict[str, str] = {}
    for path in sorted((HERE / "issues_zh").glob("*.json")):
        chunk = json.loads(path.read_bytes())
        if texts.keys() & chunk.keys():
            raise ValueError(f"Duplicate case in {path.name}")
        texts.update(chunk)
    if texts.keys() != originals.keys():
        raise ValueError("Chinese ticket IDs must match the original manifest")
    variants = {}
    for case, issue in originals.items():
        entry = _ENTRY.search(issue) or _CLASS.search(issue)
        body = texts[case]
        if not entry or not body.strip() or entry[0] in body or len(body) > 1800:
            raise ValueError(f"Invalid ticket or exposed entry point in {case}")
        variants[case] = {"plain": body, "named": f"相关入口 {entry[0]}。{body}"}
    return variants


def trial(job: tuple[str, str, str]):
    case_id, version, issue = job
    request = RunRequest(
        case_id=case_id,
        version=version,
        issue=issue,
        engine="local",
        runner="langgraph",
        timeout=30,
    )
    return run_repair(request, settings=Settings())


def evaluate(workers: int, original: dict) -> dict:
    prompts = tickets()
    if original["source_sha256"] != fingerprint():
        raise RuntimeError("Reproduce the main experiment first")
    result = {"source_sha256": fingerprint(), "prompts": prompts, "arms": {}}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for version in ("v1", "v2"):
            reference = original["versions"][version]["runs"]
            for kind in ("plain", "named"):
                jobs = [(case, version, prompt[kind]) for case, prompt in prompts.items()]
                reports = dict(zip(prompts, pool.map(trial, jobs), strict=True))
                for case, report in reports.items():
                    baseline = reference[case]["RepoPilot-Full"]
                    if (
                        report.status not in {"passed", "failed"}
                        or report.baseline_failed != baseline["baseline_failed"]
                        or report.baseline_passed != baseline["baseline_passed"]
                    ):
                        raise RuntimeError(f"{version}/{case}/{kind}: baseline or execution error")
                counts = aggregate(list(reports.values()))
                key = f"{version}/{kind}"
                result["arms"][key] = {
                    "metrics": counts,
                    "runs": {k: project(r) for k, r in reports.items()},
                }
                print(
                    key, counts["solved_first"], counts["solved"], counts["regressions"], flush=True
                )
    if fingerprint() != result["source_sha256"] or prompts != tickets():
        raise RuntimeError("Inputs changed during evaluation")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output", type=Path, help="Write or compare an alternate evidence file")
    args = parser.parse_args()
    if not 1 <= args.workers <= 12:
        parser.error("workers must be between 1 and 12")
    directory = reference_dir(None)
    path = args.output or directory / "issue_variants.json"
    original = json.loads((directory / "results.json").read_bytes())
    generated = datetime.now(timezone.utc).isoformat()
    data = evaluate(args.workers, original)
    if args.check:
        saved = json.loads(path.read_bytes())
        if data != saved["experiment"]:
            raise RuntimeError("Ticket prompts or recorded repair decisions changed")
        print("All ticket variants match.")
        return
    archive = {"generated_at": generated, "python": platform.python_version(), "experiment": data}
    write(path, json.dumps(archive, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
