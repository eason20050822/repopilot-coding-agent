"""Paired language and identifier perturbations on already-exposed programs.

Rename top-level production modules, classes and functions, and test functions
and files, in a temporary directory. Keep the test contract fixed and reject
any change to the baseline pass/fail partition after translating node ids back.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import platform
import tempfile
import tokenize
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from backend.config import Settings
from backend.graph.runner import run_repair
from backend.graph.types import Report, RunRequest
from backend.sandbox.collection import production

from .catalog import catalog, lookup
from .issue_variants import tickets
from .metrics import aggregate
from .run_swe_eval import fingerprint, write

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "experiments/robustness.json"
NEUTRAL = "Repair the observed fault while preserving the existing contract."
ARMS = ("v2/neutral", "v2/renamed", "v3/neutral", "v3/renamed", "v3/plain", "v3/named")


def rename_into(source: Path, target: Path) -> dict[str, str]:
    """Only operate on this experiment's flat, Python-only development corpus."""
    paths = sorted(source.glob("*.py"))
    if not paths or paths != sorted(source.rglob("*.py")):
        raise ValueError("Expected a flat Python project")
    symbols = {}
    texts = {}
    for path in paths:
        body = path.read_text(encoding="utf-8")
        texts[path] = body
        public = production(path.name)
        symbols[path.stem] = "part" if public else "test_unit"
        for node in ast.parse(body).body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if node.name.startswith("test_") and not public:
                    symbols[node.name] = "test_probe"
                elif public:
                    symbols[node.name] = "Obj" if isinstance(node, ast.ClassDef) else "routine"
    # Deliberately reverse name order to perturb lexical tie-breaking as well.
    translation = {
        old: f"{symbols[old]}_{i:03d}" for i, old in enumerate(sorted(symbols, reverse=True))
    }
    if translation.keys() & set(translation.values()):
        raise ValueError("Alias collision")
    for path, body in texts.items():
        tokens = tokenize.generate_tokens(io.StringIO(body).readline)
        updated = tokenize.untokenize(
            tok._replace(string=translation[tok.string])
            if tok.type == tokenize.NAME and tok.string in translation
            else tok
            for tok in tokens
        )
        destination = target / f"{translation[path.stem]}.py"
        with destination.open("x", encoding="utf-8", newline="\n") as f:
            f.write(updated)
    return translation


def _restore(test: str, inverse: dict[str, str]) -> str:
    module, *parts = test.split("::")
    stem = module.removesuffix(".py")
    names = [inverse.get(stem, stem) + ".py"]
    for item in parts:
        name, sep, param = item.partition("[")
        names.append(inverse.get(name, name) + sep + param)
    return "::".join(names)


def trial(job: tuple[str, str, str]) -> tuple[Report, dict[str, str]]:
    case, arm, issue = job
    version, mode = arm.split("/")
    _, source = lookup(case)
    with tempfile.TemporaryDirectory(prefix="rp-transfer-") as directory:
        root = Path(directory).resolve()
        mapping = {}
        if mode == "renamed":
            mapping = rename_into(source, root)
        else:
            root = source.resolve()
        req = RunRequest(
            path=str(root),
            issue=issue,
            version=version,
            engine="local",
            runner="langgraph",
            timeout=30,
        )
        events = []
        report = run_repair(req, settings=Settings(trusted=(root,)), emit=events.append)
        if any(e.data.get("timed_out") for e in events) or report.status not in {
            "passed",
            "failed",
        }:
            raise RuntimeError(f"{arm}/{case}: invalid run")
        return report, mapping


def compact(report: Report) -> dict:
    return {
        "status": report.status,
        "context_tokens": report.context_tokens,
        "full_tokens": report.full_tokens,
        "attempts": [
            {
                "rule": a.rule,
                "target": a.target,
                "passed": a.passed,
                "syntax_ok": a.syntax_ok,
                "regressions": len(a.regressions),
                "diff_sha256": hashlib.sha256(a.diff.encode()).hexdigest(),
            }
            for a in report.attempts
        ],
    }


def measure(workers: int) -> dict:
    prompts, ids = tickets(), list(catalog())
    published = json.loads((HERE / "results.json").read_bytes())
    if published["source_sha256"] != fingerprint():
        raise ValueError("Stale reference baselines")
    result = {"source_sha256": fingerprint(), "neutral": NEUTRAL, "renamings": {}, "arms": {}}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for arm in ARMS:
            kind = arm.split("/")[1]
            jobs = [(case, arm, prompts[case].get(kind, NEUTRAL)) for case in ids]
            reports = {}
            for case, (report, mapping) in zip(ids, pool.map(trial, jobs), strict=True):
                if mapping and result["renamings"].setdefault(case, mapping) != mapping:
                    raise RuntimeError("Inconsistent identifier map")
                inverse = {v: k for k, v in mapping.items()}
                ref = published["versions"]["v2"]["runs"][case]["RepoPilot-Full"]
                for field in ("baseline_passed", "baseline_failed"):
                    actual = sorted(_restore(t, inverse) for t in getattr(report, field))
                    if actual != sorted(ref[field]):
                        raise RuntimeError(
                            f"{arm}/{case}: {field} changed {actual!r} vs {ref[field]!r}"
                        )
                reports[case] = report
            metrics = aggregate(list(reports.values()))
            result["arms"][arm] = {
                "metrics": metrics,
                "runs": {k: compact(r) for k, r in reports.items()},
            }
            print(
                arm, metrics["solved_first"], metrics["solved"], metrics["regressions"], flush=True
            )
    result["prompts_sha256"] = hashlib.sha256(
        json.dumps(prompts, sort_keys=True).encode()
    ).hexdigest()
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, choices=range(1, 13), default=4)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    result = measure(args.workers)
    if args.check:
        stored = json.loads(args.output.read_bytes())
        if result != stored["experiment"]:
            raise RuntimeError("Perturbation outcomes changed")
        return
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "experiment": result,
    }
    write(args.output, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
