"""Run the paired, frozen v5 study. Use docs/V5_TRACE_DELTA_PROTOCOL.md for the order."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from backend.config import PROJECT
from backend.harness_v4.edits import sha
from backend.harness_v4.execution import SECONDS, check, production_files, run_proposal, valid_base
from backend.harness_v4.local import completion, stamp
from backend.harness_v4.protocol import ROUNDS
from backend.harness_v5 import card, delta, execution, gpu, sandbox

from . import transfer, v5_lock
from .generalization import SPLITS
from .run_swe_eval import write
from .v4_harness import VERSIONS, checked_reply, project, read, save
from .v5_design import ARMS, active, base_view, convert, done, key, outcomes, prompts

ROOT = PROJECT / ".local/v5"
FIELDS = ("issue", "files", "baseline", "observation", "focus", "prepared_at")


def _digest(row: dict) -> str:
    return sha(json.dumps({k: row[k] for k in FIELDS}, sort_keys=True))


def _load(path: Path) -> dict:
    row = read(path)
    if row["prepared_sha256"] != _digest(row):
        raise ValueError("Baseline or observation changed")
    return row


def _map(items, function, workers):
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(function, items))


def prepare(group: str, source: Path, folder: Path, names: list[str], workers: int):
    def one(name: str):
        path = folder / f"{name}.json"
        if path.exists():
            _load(path)
            return
        with project(group, source, name) as (issue, ws):
            files = production_files(ws.root)
            baseline = check(ws.run_pytest(timeout=SECONDS))
            valid_base(baseline)
            trace = sandbox.collect(ws, files, baseline)
        focus = delta.select(files, baseline, trace)
        row = {
            "issue": issue,
            "files": files,
            "baseline": baseline,
            "observation": trace,
            "focus": focus,
            "card": None,
            "prepared_at": stamp(),
            "arms": {a: {"turns": [], "shadow": None, "extra": None} for a in ARMS[group]},
        }
        save(path, {**row, "prepared_sha256": _digest(row)})
        print("baseline", name, focus["status"], trace["suite"]["duration_ms"], flush=True)

    _map(names, one, workers)


def _make_cards(client, folder, rows):
    for name, row in rows.items():
        if row["card"] is None:
            row["card"] = card.build(row["focus"], lambda s: gpu.tokenize(client, s))
            save(folder / f"{name}.json", row)
        card.verify(row["focus"], row["card"])


def _draw(client, path: Path, request: dict, session: str) -> dict:
    """An interrupted slot remains charged. There is no second observation or redraw."""
    reserved = {
        "session": session,
        "at": stamp(),
        "request_sha256": sha(json.dumps(request, sort_keys=True)),
    }
    with path.with_suffix(".reserved").open("x", encoding="utf8", newline="\n") as out:
        json.dump(reserved, out)
    receipt = {**completion(client, request), "reservation": reserved}
    save(path, receipt)
    return receipt


def _receipt(folder: Path, slot: str, request: dict) -> dict:
    raw = read(folder / f"{slot}.json")
    if raw["reservation"] != read(folder / f"{slot}.reserved") or raw["reservation"][
        "request_sha256"
    ] != sha(json.dumps(request, sort_keys=True)):
        raise ValueError("Inconsistent charge record")
    checked_reply(raw, request)
    return raw


def infer(folder: Path, rows: dict, queue: list[tuple[str, str]], runtime: Path):
    pending = [key(*pair) for pair in queue if not (folder / f"{key(*pair)}.json").exists()]
    if any((folder / f"{s}.reserved").exists() for s in pending):
        raise RuntimeError("Interrupted request. Do not redraw the slot")
    if pending:
        session = uuid4().hex
        with gpu.server(runtime, folder / "server.log") as (client, record):
            _make_cards(client, folder.parent, rows)
            requests = prompts(rows, queue)
            for slot in pending:
                path = folder / f"{slot}.json"
                raw = _draw(client, path, requests[slot], session)
                checked_reply(raw, requests[slot])
                usage = raw["response"]["usage"]
                print(
                    "charged",
                    slot,
                    raw["started_at"],
                    usage["prompt_tokens"],
                    usage["completion_tokens"],
                    raw["inference_ms"],
                    flush=True,
                )
        save(folder / "sessions" / f"{session}.json", {**record, "slots": pending})
    requests = prompts(rows, queue)
    for name, arm in queue:
        slot = key(name, arm)
        raw = _receipt(folder, slot, requests[slot])
        proposal = convert(arm, checked_reply(raw, requests[slot]), rows[name]["files"])
        if digest := proposal["sha256"]:
            path = folder / f"{slot}.{digest}.patch"
            if path.exists() and sha(path.read_bytes().decode("utf8")) != digest:
                raise RuntimeError("A proposal has been modified")
            write(path, proposal["diff"])
        print("proposal", slot, proposal["reason"] or "review", flush=True)


def decision_for(folder, slot, proposal, reviews) -> str:
    if not proposal["sha256"]:
        return "blocked"
    digest = proposal["sha256"]
    path = folder / f"{slot}.{digest}.patch"
    if (
        sha(path.read_bytes().decode("utf8")) != digest
        or sha(proposal["diff"]) != digest
        or reviews.get(digest) not in ("approved", "denied")
    ):
        raise ValueError("A review decision must match the exact proposed bytes")
    return reviews[digest]


def evaluate(group: str, source: Path, folder: Path, rows: dict, queue: list, workers: int):
    requests = prompts(rows, queue)
    reviews = read(folder / "decisions.json") if (folder / "decisions.json").exists() else {}
    by_name = defaultdict(list)
    # Resolve all approvals before executing any edit in the pending batch.
    for name, arm in queue:
        slot = key(name, arm)
        receipt = _receipt(folder, slot, requests[slot])
        reply = checked_reply(receipt, requests[slot])
        proposal = convert(arm, reply, rows[name]["files"])
        review = decision_for(folder, slot, proposal, reviews)
        by_name[name].append((arm, receipt, reply, proposal, review))

    def one(name: str):
        row = rows[name]
        for arm, receipt, reply, proposal, review in by_name[name]:
            base = base_view(row, arm)
            with project(group, source, name) as (issue, ws):
                if issue != base["issue"]:
                    raise RuntimeError("Issue changed")
                if arm == "v4":
                    result = run_proposal(ws, base, proposal, review, base["turns"])
                else:
                    result = execution.evaluate(
                        ws,
                        base["files"],
                        base["baseline"],
                        delta.coverage(row["observation"]),
                        reply,
                        proposal,
                        review,
                        base["turns"],
                    )
            turn = {
                **receipt,
                "reply": reply,
                "proposal": proposal,
                **result,
                "finished_at": stamp(),
            }
            turn["turn_sha256"] = sha(json.dumps(turn, sort_keys=True))
            base["turns"].append(turn)
            save(folder.parent / f"{name}.json", row)
            print(
                "online",
                key(name, arm),
                len(base["turns"]),
                result.get("decision", "v4"),
                "compiled",
                result["compiled"],
                "pass",
                result["passed"],
                flush=True,
            )

    _map(by_name, one, workers)


def require_complete(cohorts: dict, *, shadow: bool):
    if set(cohorts) != set(ARMS):
        raise ValueError("Both cohorts must be complete")
    for group, cohort in cohorts.items():
        if not cohort["runs"]:
            raise ValueError("Missing cohort")
        for row in cohort["runs"].values():
            if set(row["arms"]) != set(ARMS[group]):
                raise ValueError("Missing arm")
            for arm, variant in row["arms"].items():
                if not done(variant["turns"]):
                    raise ValueError("Finish all online attempts in both cohorts first")
                if shadow:
                    outcomes(row, arm)


def remeasure(group: str, source: Path, name: str, row: dict, arm: str, turn: dict) -> dict | None:
    if not turn["compiled"]:
        return None
    start = stamp()
    with project(group, source, name) as (issue, ws):
        if row["issue"] != issue:
            raise RuntimeError("Changed source")
        if arm == "v4":
            p = turn["proposal"]
            if p != convert(arm, turn["reply"], row["files"]):
                raise ValueError("V4 proposal changed")
            rerun = run_proposal(ws, base_view(row, arm), p, turn["review"], [])
            if not rerun["compiled"]:
                raise RuntimeError("A compiled patch failed to replay")
            result = {k: rerun[k] for k in ("test", "fixed", "regressions", "passed")}
        else:
            result = execution.shadow(ws, row["files"], row["baseline"], turn)
    return {
        **result,
        "sha256": turn["proposal"]["sha256"],
        "started_at": start,
        "finished_at": stamp(),
    }


def measure(group: str, source: Path, folder: Path, cohorts: dict, workers: int):
    require_complete(cohorts, shadow=False)
    rows = cohorts[group]["runs"]

    def one(name: str):
        row = rows[name]
        for arm, variant in row["arms"].items():
            if variant["shadow"] is not None:
                outcomes(row, arm)
                continue
            variant["shadow"] = [
                remeasure(group, source, name, row, arm, t) for t in variant["turns"]
            ]
            score = outcomes(row, arm)
            save(folder / f"{name}.json", row)
            print("shadow", key(name, arm), score, flush=True)

    _map(rows, one, workers)


def accept(group: str, source: Path, folder: Path, cohorts: dict, workers: int):
    require_complete(cohorts, shadow=True)
    from .v4_acceptance import accept as additional

    rows = cohorts[group]["runs"]

    def one(name: str):
        row = rows[name]
        for arm, variant in row["arms"].items():
            if variant["turns"][-1]["passed"] and variant["extra"] is None:
                variant["accept_started_at"] = stamp()
                variant["extra"] = additional(group, name, source, base_view(row, arm))
                variant["accept_finished_at"] = stamp()
                save(folder / f"{name}.json", row)
                print("acceptance", key(name, arm), "complete", flush=True)

    _map(rows, one, workers)


def _cohorts(root: Path, populations: dict, identity: dict) -> dict:
    cohorts = {}
    for group, names in populations.items():
        folder = root / group
        metadata = read(folder / "batch.json")
        if metadata["identity"] != identity or metadata["group"] != group:
            raise RuntimeError("Mixed study identity")
        sessions = {p.stem: read(p) for p in sorted(folder.glob("wave-*/sessions/*.json"))}
        rows = {k: _load(folder / f"{k}.json") for k in names}
        slots = {
            f"wave-{i}/{key(k, a)}"
            for k, r in rows.items()
            for a, v in r["arms"].items()
            for i in range(1, len(v["turns"]) + 1)
        }
        charged = {
            p.relative_to(folder).with_suffix("").as_posix()
            for p in folder.glob("wave-*/*.reserved")
        }
        if charged != slots:
            raise RuntimeError("An extra or missing reservation must not be discarded")
        cohorts[group] = {"python": metadata["python"], "sessions": sessions, "runs": rows}
    return cohorts


def archive(identity: dict, source: Path, cohorts: dict, output: Path):
    from .v5_verify import audit

    require_complete(cohorts, shadow=True)
    study = {
        "identity": identity,
        "published_at": stamp(),
        "cohorts": cohorts,
        "quixbugs_license": (source / "LICENSE").read_text(encoding="utf8"),
    }
    audit(study)
    output.parent.mkdir(parents=True, exist_ok=True)
    # One JSON file with compact values. Keep the full, lossless requests and responses.
    with output.open("x", encoding="utf8", newline="\n") as out:
        json.dump(study, out, ensure_ascii=False, separators=(",", ":"))
        out.write("\n")
    print("archived", output.name, output.stat().st_size, flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "phase", choices=["baseline", "infer", "evaluate", "shadow", "accept", "archive"]
    )
    cli.add_argument("--group", choices=VERSIONS, default="projects")
    cli.add_argument("--wave", type=int, choices=range(1, ROUNDS + 1))
    cli.add_argument("--source", type=Path, default=PROJECT / ".local/v3/public-source")
    cli.add_argument("--runtime", type=Path, default=PROJECT.parent / ".local/hop")
    cli.add_argument("--work", type=Path, default=ROOT / "study")
    cli.add_argument("--out", type=Path, default=ROOT / "v5_trace_delta.json")
    cli.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    args = cli.parse_args()
    group = args.group
    if args.phase != "archive" and (
        sys.version_info[:2] != VERSIONS[group] or sys.implementation.name != "cpython"
    ):
        cli.error(f"Use CPython {VERSIONS[group]} for {group}")
    if args.phase in ("infer", "evaluate") and args.wave is None:
        cli.error("--wave is required")
    source = args.source.resolve()
    populations = {"projects": list(SPLITS["blind"]), "quixbugs": list(transfer.inputs(source))}
    names = populations[group]
    identity = v5_lock.registered()
    folder = args.work.resolve() / group
    marker = folder / "batch.json"
    metadata = {"identity": identity, "python": platform.python_version(), "group": group}
    if args.phase == "baseline" and not marker.exists():
        save(marker, metadata)
    if args.phase != "archive" and read(marker) != metadata:
        raise RuntimeError("Stale or mismatched experiment")
    if args.phase == "baseline":
        prepare(group, source, folder, names, args.workers)
    elif args.phase in ("infer", "evaluate"):
        rows = {name: _load(folder / f"{name}.json") for name in names}
        queue = active(group, rows, args.wave)
        wave = folder / f"wave-{args.wave}"
        wave.mkdir(exist_ok=True)
        if args.phase == "infer":
            infer(wave, rows, queue, args.runtime.resolve())
        else:
            evaluate(group, source, wave, rows, queue, args.workers)
    else:
        cohorts = _cohorts(folder.parent, populations, identity)
        if args.phase == "shadow":
            measure(group, source, folder, cohorts, args.workers)
        elif args.phase == "accept":
            accept(group, source, folder, cohorts, args.workers)
        else:
            archive(identity, source, cohorts, args.out.resolve())
    if v5_lock.registered() != identity or list(transfer.inputs(source)) != populations["quixbugs"]:
        raise RuntimeError("Inputs or harness changed during execution")


if __name__ == "__main__":
    main()
