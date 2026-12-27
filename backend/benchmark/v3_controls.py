"""Ablate one part at a time at the public graph boundaries of the frozen solver."""

from __future__ import annotations

import argparse
import json
import platform
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from functools import partial
from time import perf_counter

from backend.config import Settings
from backend.graph.nodes import Runtime, State
from backend.graph.runner import _invoke, _route
from backend.graph.types import Node, Report, RunRequest
from backend.sandbox import Workspace

from .catalog import available, lookup
from .controls import project
from .freeze import HERE, verify_suite
from .generalization import SPLITS, reference
from .metrics import aggregate
from .robustness import compact
from .run_swe_eval import fingerprint, write

ARMS = {
    "reference": "完整 v3",
    "no-spectrum": "移除生产行覆盖统计",
    "no-relations": "移除静态关系摘要",
    "no-calls": "切断调用图边",
    "v2-planner": "换用 v2 候选、排序与早停",
}
OUTPUT = HERE / "experiments/controls.json"


def trial(case_id: str, arm: str) -> Report:
    if arm not in ARMS:
        raise ValueError(arm)
    case, source = lookup(case_id)
    req = RunRequest(case_id=case_id, version="v3", engine="local", runner="python", timeout=30)
    prior = req.model_copy(update={"version": "v2"})
    with Workspace(source) as ws:
        rt = Runtime(
            req,
            case.issue,
            ws,
            Settings(),
            "python",
            "local",
            lambda e: None,
            None,
            lambda: False,
            perf_counter(),
        )
        state: State = {}
        step: Node = "INDEX_REPO"
        for _ in range(10 + 7 * rt.limit):
            rt.request = prior if arm == "v2-planner" and step == "PLAN_PATCH" else req
            if step == "LOCALIZE":
                if arm == "no-spectrum":
                    state["baseline"] = replace(state["baseline"], spectrum={})
                elif arm == "no-calls":
                    state["index"].calls.clear()
            state.update(_invoke(state, name=step, rt=rt))
            if step == "LOCALIZE" and arm == "no-relations":
                ctx = state["context"]
                snippets = tuple(replace(s, facts=()) for s in ctx.snippets)
                # Drop only the displayed support lines; retain snippet bodies,
                # declared fields, links, rank, and measured observations.
                rows = [
                    row
                    for row in ctx.repo_map.splitlines()
                    if not any(s.facts and row.startswith(s.name + " (") for s in ctx.snippets)
                ]
                state["context"] = replace(ctx, snippets=snippets, repo_map="\n".join(rows))
            if step == "APPLY_AND_VERIFY" and state["latest"].timed_out:
                last = state["attempts"][-1]
                if last.passed or not last.rolled_back or last.detail != "pytest timeout":
                    raise RuntimeError(f"{arm}/{case_id}: invalid timeout accounting")
            if step == "FINAL_REPORT":
                return state["report"]
            step = _route(state, name=step)
    raise RuntimeError("Exceeded graph transition budget")


def measure(workers: int) -> dict:
    locked = verify_suite()
    result = json.loads(reference(None)[0].read_bytes())
    if any(result[k] != v for k, v in locked.items()) or result["source_sha256"] != fingerprint(
        extended=True
    ):
        raise RuntimeError("Reproduce the registered experiment first")
    ids = list(available())
    data = {**locked, "source_sha256": result["source_sha256"], "arms": {}}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for arm, title in ARMS.items():
            reports = dict(zip(ids, pool.map(partial(trial, arm=arm), ids), strict=True))
            for case_id, report in reports.items():
                ref = Report.model_validate(
                    result["versions"]["v3"]["runs"][case_id]["RepoPilot-Full"]
                )
                if (
                    report.status not in {"passed", "failed"}
                    or report.baseline_failed != ref.baseline_failed
                    or report.baseline_passed != ref.baseline_passed
                ):
                    raise RuntimeError(f"{arm}/{case_id}: baseline or execution mismatch")
                if arm == "reference" and project(report) != project(ref):
                    raise RuntimeError(f"{arm}/{case_id}: Python driver differs from LangGraph")
            metrics = {
                name: aggregate([reports[k] for k in keys])
                for name, keys in {**SPLITS, "all": ids}.items()
            }
            data["arms"][arm] = {
                "title": title,
                "metrics": metrics,
                "runs": {i: compact(r) for i, r in reports.items()},
            }
            print(arm, "Pass@3", {k: m["solved"] for k, m in metrics.items()}, flush=True)
    if verify_suite() != locked:
        raise RuntimeError("Frozen files changed during the experiment")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 13), default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = measure(args.workers)
    if args.check:
        if result != json.loads(OUTPUT.read_bytes())["experiment"]:
            raise RuntimeError("v3 controls differ from the published study")
    else:
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "python": platform.python_version(),
            "experiment": result,
        }
        write(OUTPUT, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
