"""A fixed, disposable child for instrumentation and ordered, exact pytest subsets."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from backend.harness_v4.execution import SECONDS, check, production_files
from backend.sandbox import TestResult, Workspace
from backend.sandbox.collection import collection_settings
from backend.sandbox.runner import _environment, _kill_tree, _Log, _outcomes

from .symbols import Symbols
from .trace import MAX_EVENTS

MAX_REPORT = 16_000_000


def _bounded(root: Path, job: dict, timeout: float) -> tuple[dict, dict]:
    """Only the trusted host can place control files outside the child snapshot."""
    if (
        type(timeout) not in (int, float)
        or not math.isfinite(timeout)
        or not 0 < timeout <= SECONDS
    ):
        raise ValueError("Expected a bounded deadline")
    base = root.parent
    scratch = root / ".pytest-scratch"
    scratch.mkdir()
    rules = collection_settings(root)
    config = "[pytest]\n" + "".join(f"{key} = {' '.join(items)}\n" for key, items in rules.items())
    (base / "pytest.ini").write_text(config, encoding="utf8")
    (base / "job.json").write_text(json.dumps(job), encoding="utf8")
    worker = Path(__file__).with_name("_worker.py").resolve()
    command = [sys.executable, "-I", "-B", "-u", "-X", "utf8", str(worker)]
    log = _Log(None)
    start = time.monotonic()
    timed_out = False
    with subprocess.Popen(
        command,
        cwd=root,
        env=_environment(scratch),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=os.name != "nt",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:

        def drain():
            assert process.stdout is not None
            while raw := process.stdout.readline(4096):
                log.append(raw.decode("utf-8", errors="replace"))

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(process)
        except BaseException:
            _kill_tree(process)
            raise
        finally:
            reader.join()
    outcomes = _outcomes(base / "nodes.jsonl")
    result = check(
        TestResult(
            returncode=124 if timed_out else process.returncode,
            output=log.render(),
            timed_out=timed_out,
            passed=[k for k, v in outcomes.items() if v == "passed"],
            failed=[k for k, v in outcomes.items() if v == "failed"],
            skipped=[k for k, v in outcomes.items() if v == "skipped"],
            duration_ms=round((time.monotonic() - start) * 1000),
        )
    )
    if timed_out:
        return result, {}
    data = base / "observation.json"
    if not data.is_file() or not 0 < data.stat().st_size <= MAX_REPORT:
        raise RuntimeError(f"Incomplete or oversized observation ({process.returncode})")
    return result, json.loads(data.read_bytes())


def same_cases(left: dict, right: dict) -> bool:
    keys = ("returncode", "passed", "failed", "skipped", "timed_out")
    return all(left[k] == right[k] for k in keys)


def collect(
    ws: Workspace,
    files: dict[str, str],
    baseline: dict,
    *,
    budget: int = MAX_EVENTS,
    timeout: float = SECONDS,
) -> dict:
    if type(budget) is not int or not 1 <= budget <= MAX_EVENTS:
        raise ValueError("Invalid per-test budget")
    with Workspace(ws.root, max_files=ws.max_files, max_bytes=ws.max_bytes) as copy:
        if files != production_files(copy.root):
            raise ValueError("Only an exact production snapshot can be instrumented")
        functions = Symbols(files).functions
        test, records = _bounded(
            copy.root, {"mode": "trace", "functions": functions, "budget": budget}, timeout
        )
    valid = (
        not test["timed_out"]
        and same_cases(baseline, test)
        and set(test["passed"] + test["failed"]) <= records.keys()
    )
    if valid:
        for record in records.values():
            if record["events"] > budget or not record["functions"].keys() <= functions.keys():
                raise ValueError("Unexpected trace scope")
    return {"valid": valid, "suite": test, "budget": budget, "records": records if valid else {}}


def probe(ws: Workspace, baseline: dict, plan: dict, *, timeout: float = SECONDS) -> dict:
    """IDs select already collected items. They are never passed as CLI switches."""
    if set(plan) != {"old", "broken"} or any(type(v) is not list for v in plan.values()):
        raise ValueError("Invalid probe plan")
    old, broken = plan["old"], plan["broken"]
    ordered = old + broken
    if (
        not broken
        or not set(old) <= set(baseline["passed"])
        or set(broken) != set(baseline["failed"])
        or len(set(ordered)) != len(ordered)
        or any(not isinstance(k, str) or "::" not in k for k in ordered)
    ):
        raise ValueError("Probe must be a subset of the original suite with all failures")
    with Workspace(ws.root, max_files=ws.max_files, max_bytes=ws.max_bytes) as copy:
        test, observed = _bounded(copy.root, {"mode": "probe", **plan}, timeout)
    return assess(plan, test, observed)


def assess(plan: dict, test: dict, observed: dict) -> dict:
    old, broken = plan["old"], plan["broken"]
    ordered = old + broken
    order, stop = observed.get("order", []), observed.get("stop", "")
    expected = ordered[: ordered.index(stop) + 1] if stop and stop in old else ordered
    lost = sorted(set(old) & set(test["failed"] + test["skipped"]))
    valid = (
        not test["timed_out"]
        and test["returncode"] in (0, 1)
        and order == expected
        and set(order) == set(test["passed"] + test["failed"] + test["skipped"])
        and lost == ([stop] if stop else [])
        and not (set(test["skipped"]) & set(broken))
    )
    return {
        "plan": plan,
        "order": order,
        "stop": stop,
        "valid": valid,
        "test": test,
        "fixed": sorted(set(broken) & set(test["passed"])) if valid else [],
        "lost": lost if valid else [],
    }
