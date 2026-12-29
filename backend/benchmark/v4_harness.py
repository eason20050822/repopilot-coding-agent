"""Batch protocol v4, resumable only at existing receipts. See docs/V4_HARNESS_PROTOCOL.md."""

from __future__ import annotations

import argparse
import json
import platform
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from backend.config import PROJECT
from backend.harness_v4.edits import sha, translate
from backend.harness_v4.execution import SECONDS, check, production_files, run_proposal, valid_base
from backend.harness_v4.local import completion, launch, stamp
from backend.harness_v4.protocol import ROUNDS, compose, evidence
from backend.sandbox import Workspace

from . import transfer, v4_lock
from .catalog import lookup
from .generalization import SPLITS
from .run_swe_eval import write
from .v4_acceptance import accept
from .v4_verify import audit, completed

VERSIONS = {"projects": (3, 11), "quixbugs": (3, 12)}


def read(path: Path):
    return json.loads(path.read_bytes())


def save(path: Path, data: dict) -> None:
    write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


@contextmanager
def project(group: str, source: Path, name: str):
    if group == "projects":
        item, path = lookup(name)
        with Workspace(path) as workspace:
            yield item.issue, workspace
        return
    with tempfile.TemporaryDirectory(prefix="rp-v4-") as temp:
        path = Path(temp).resolve()
        issue = transfer.setup(source, path, name)
        with Workspace(path) as workspace:
            yield issue, workspace


def prepare(group: str, source: Path, folder: Path, names: list[str], workers: int):
    def one(name: str):
        path = folder / f"{name}.json"
        if path.exists():
            return
        with project(group, source, name) as (issue, ws):
            files = production_files(ws.root)
            base = check(ws.run_pytest(timeout=SECONDS))
            valid_base(base)
            save(
                path,
                {"issue": issue, "files": files, "baseline": base, "turns": [], "extra": None},
            )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, names))
    print(group, "baselines", len(names), stamp())


def inputs_for(rows: dict) -> dict:
    evidence_rows = [
        evidence(v["issue"], v["files"], v["baseline"], v["turns"]) for v in rows.values()
    ]
    return dict(zip(rows, compose(evidence_rows), strict=True))


def checked_reply(record: dict, request: dict) -> str:
    if record["request"] != request:
        raise RuntimeError("Unexpected request during resume")
    choices = record["response"]["choices"]
    if len(choices) != 1:
        raise ValueError("Expected exactly one response")
    answer = choices[0]["message"]["content"]
    if not isinstance(answer, str):
        raise ValueError("Expected a string from the local server")
    return answer


def infer(folder: Path, rows: dict, runtime: Path):
    requests = inputs_for(rows)
    pending = [k for k in rows if not (folder / f"{k}.json").exists()]
    if pending:
        with launch(
            runtime / "bin/llama-server.exe",
            runtime / (v4_lock.MODEL + ".gguf"),
            folder / "server.log",
        ) as client:
            for key in pending:
                path = folder / f"{key}.json"
                prompt = requests[key]
                # A half-finished call is ambiguous. Never silently request it again.
                with path.with_suffix(".reserved").open("x", encoding="utf-8") as stream:
                    stream.write(stamp() + "\n" + sha(json.dumps(prompt, sort_keys=True)))
                receipt = completion(client, prompt)
                save(path, receipt)
                answer = checked_reply(receipt, prompt)
                usage = receipt["response"]["usage"]
                print(
                    key,
                    receipt["started_at"],
                    usage["completion_tokens"],
                    "tokens",
                    receipt["inference_ms"],
                    "ms",
                    len(answer),
                    "chars",
                    flush=True,
                )
    for key, row in rows.items():
        record = read(folder / f"{key}.json")
        proposal = translate(checked_reply(record, requests[key]), row["files"])
        if proposal["diff"]:
            path = folder / f"{key}.{proposal['sha256']}.patch"
            write(path, proposal["diff"])
        print(key, proposal["reason"] or "review", proposal["detail"], flush=True)


def evaluate(group: str, source: Path, folder: Path, active: dict, workers: int):
    requests = inputs_for(active)
    decisions = read(folder / "decisions.json") if (folder / "decisions.json").exists() else {}

    def evaluate_one(key: str):
        row = active[key]
        receipt = read(folder / f"{key}.json")
        answer = checked_reply(receipt, requests[key])
        proposal = translate(answer, row["files"])
        digest = proposal["sha256"]
        review = "blocked"
        if digest:
            path = folder / f"{key}.{digest}.patch"
            if sha(path.read_text(encoding="utf-8")) != digest:
                raise ValueError("Review file does not match the model answer")
            review = decisions[digest]
        with project(group, source, key) as (issue, ws):
            if row["issue"] != issue:
                raise ValueError("Project issue changed during experiment")
            outcome = run_proposal(ws, row, proposal, review, row["turns"])
        row["turns"].append(
            {
                **receipt,
                "reply": answer,
                "proposal": proposal,
                **outcome,
                "finished_at": stamp(),
            }
        )
        save(folder.parent / f"{key}.json", row)
        print(
            key,
            len(row["turns"]),
            "passed" if outcome["passed"] else "unsolved",
            "compiled",
            outcome["compiled"],
            "reverted",
            outcome["rolled_back"],
            flush=True,
        )

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(evaluate_one, active))


def batches(folder: Path, external: list[str]) -> dict:
    groups = {}
    for cohort, names in (("projects", SPLITS["blind"]), ("quixbugs", external)):
        base = folder / cohort
        rows = {key: read(base / f"{key}.json") for key in names}
        if len(rows) != len(names) or not all(completed(r) for r in rows.values()):
            raise ValueError("Finish both complete inference cohorts before additional acceptance")
        groups[cohort] = {"python": read(base / "batch.json")["python"], "runs": rows}
    return groups


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=["baseline", "infer", "evaluate", "accept", "archive"])
    cli.add_argument("--group", choices=VERSIONS, default="projects")
    cli.add_argument("--wave", type=int, choices=range(1, ROUNDS + 1))
    cli.add_argument("--runtime", type=Path, default=PROJECT / ".local/v4/runtime")
    cli.add_argument("--work", type=Path, default=PROJECT / ".local/v4/study")
    cli.add_argument("--source", type=Path, default=PROJECT / ".local/v3/public-source")
    cli.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    cli.add_argument("--out", type=Path, default=PROJECT / ".local/v4/v4_harness.json")
    args = cli.parse_args()
    group = args.group
    if args.phase != "archive" and (
        sys.version_info[:2] != VERSIONS[group] or sys.implementation.name != "cpython"
    ):
        cli.error(f"Use CPython {VERSIONS[group]} for {group}")
    if args.phase in ("infer", "evaluate") and args.wave is None:
        cli.error("--wave is required for model and evaluation phases")
    source = args.source.resolve()
    external = list(transfer.inputs(source))
    names = SPLITS["blind"] if group == "projects" else external
    identity = {**v4_lock.identity(), "protocol_commit": v4_lock.revision()}
    folder = args.work.resolve() / group
    marker = folder / "batch.json"
    batch = {"identity": identity, "python": platform.python_version(), "group": group}
    if args.phase == "baseline" and not marker.exists():
        save(marker, batch)
    if read(marker)["identity"] != identity or (args.phase != "archive" and read(marker) != batch):
        raise RuntimeError("Stale or mismatched run folder")
    if args.phase == "baseline":
        prepare(group, source, folder, names, args.workers)
    elif args.phase in ("infer", "evaluate"):
        rows = {k: read(folder / f"{k}.json") for k in names}
        if any(not completed(row) and len(row["turns"]) < args.wave - 1 for row in rows.values()):
            raise RuntimeError("Missing prior turns")
        active = {
            k: r for k, r in rows.items() if not completed(r) and len(r["turns"]) == args.wave - 1
        }
        wave = folder / f"wave-{args.wave}"
        wave.mkdir(exist_ok=True)
        if args.phase == "infer":
            infer(wave, active, args.runtime.resolve())
        else:
            evaluate(group, source, wave, active, args.workers)
    else:
        for scope in VERSIONS:
            if read(folder.parent / scope / "batch.json")["identity"] != identity:
                raise ValueError("Mixed protocols")
        cohorts = batches(folder.parent, external)
        if args.phase == "accept":
            for k, row in cohorts[group]["runs"].items():
                if row["turns"][-1]["passed"] and row["extra"] is None:
                    row["extra"] = accept(group, k, source, row)
                    save(folder / f"{k}.json", row)
                    print(k, "extra", row["extra"], flush=True)
        else:
            study = {
                "identity": identity,
                "published_at": stamp(),
                "cohorts": cohorts,
                "quixbugs_license": (source / "LICENSE").read_text(encoding="utf-8"),
            }
            checked = audit(study)
            if args.out.exists():
                raise FileExistsError("Choose a new archive; the existing file is preserved")
            save(args.out, study)
            for scope in cohorts:
                print(scope, checked[scope]["metrics"])
    if identity != {**v4_lock.identity(), "protocol_commit": v4_lock.revision()}:
        raise RuntimeError("Protocol changed during execution")
    if external != list(transfer.inputs(source)):
        raise RuntimeError("External source changed")


if __name__ == "__main__":
    main()
