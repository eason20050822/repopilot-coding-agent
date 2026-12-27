"""Explain lost deterministic repairs and the sensitivity to the external line guard.

These are diagnostics on completed records. They never supply a hint to the graph.
The unguarded replay needs a separately reviewed patch digest and still has the
original wall clock timeout. No unguarded execution occurs when reading archives.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from backend.config import PROJECT
from backend.engine.v3 import search
from backend.sandbox import Workspace
from backend.sandbox.patch import apply_diff

from . import transfer
from .recording import TIMEOUT
from .run_swe_eval import write
from .verify_patches import digest

OUTPUT = transfer.ARCHIVE.with_name("transfer_probes.json")


def observe(source: Path, name: str, study: dict, total: int) -> list:
    snapshots = []

    def capture(frame, event, arg):
        if event == "return" and frame.f_code is search.candidates.__code__:
            snapshots.append(list(arg))

    previous = sys.getprofile()
    sys.setprofile(capture)
    try:
        replay = transfer.execute(source, name, "v3", source, 0, "")
    finally:
        sys.setprofile(previous)
    if transfer.compact(replay, total) != study["arms"]["v3"]["runs"][name]:
        raise RuntimeError("Observed repair diverged from the primary trial")
    result = []
    originals = {}
    for batch in snapshots:
        ranks = []
        for rank, item in enumerate(batch[:64], 1):
            path = item.unit.snippet.path
            if path not in originals:
                originals[path] = (source / path).read_text(encoding="utf-8")
            patch = search._render(originals, item)
            if patch:
                ranks.append({"rank": rank, "sha256": digest(patch), **item.describe()})
        result.append(ranks)
    return result


def without_line_guard(source: Path, records: Path, study: dict, approved: set[str]) -> list:
    results = {}
    for name, run in study["arms"]["body"]["runs"].items():
        record = json.loads((records / f"body-{name}.json").read_bytes())
        if (
            record["identity"] != study["identity"]
            or record["mode"] != "body"
            or record["name"] != name
            or transfer.compact(record, sum(map(len, run["baseline"].values()))) != run
        ):
            raise RuntimeError("Stale transfer records")
        for step in record["report"]["attempts"]:
            if len(step["failures"]) != 1 or "production line limit" not in step["detail"]:
                continue
            sha = digest(step["diff"])
            if sha in results:
                continue
            if sha not in approved or not step["syntax_ok"]:
                raise RuntimeError(f"Review this patch before using --reviewed-sha {sha}")
            with tempfile.TemporaryDirectory() as tmp:
                project = Path(tmp)
                transfer.setup(source, project, name)
                (project / "conftest.py").write_bytes((source / "conftest.py").read_bytes())
                with Workspace(project) as ws:
                    before = ws.run_pytest(timeout=TIMEOUT)
                    apply_diff(ws.root, step["diff"])
                    after = ws.run_pytest(timeout=TIMEOUT)
                    if any(t.timed_out or t.returncode not in (0, 1) for t in (before, after)):
                        raise RuntimeError("Unguarded diagnostic did not complete")
                    results[sha] = {"name": name, "sha256": sha}
                    for label, tests in (("original", before), ("patched", after)):
                        results[sha][label] = {
                            k: sorted(getattr(tests, k)) for k in ("passed", "failed", "skipped")
                        }
    if approved != set(results):
        raise RuntimeError("Unused reviewed digest")
    return list(results.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--records", type=Path, default=PROJECT / ".local/transfer")
    parser.add_argument("--reviewed-sha", action="append", default=[])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or sys.implementation.name != "cpython":
        parser.error("Use CPython 3.12")
    source = args.source.resolve()
    counts = transfer.inputs(source)
    study = json.loads(transfer.ARCHIVE.read_bytes())
    if study["identity"] != transfer.identity():
        raise RuntimeError("Stale transfer protocol")
    first, second = [set(study["arms"][k]["metrics"]["passed"]) for k in ("v2", "v3")]
    loss = {name: observe(source, name, study, counts[name]) for name in sorted(first - second)}
    probes = without_line_guard(source, args.records.resolve(), study, set(args.reviewed_sha))
    data = {"identity": study["identity"], "loss": loss, "unguarded": probes}
    if args.check:
        if data != json.loads(OUTPUT.read_bytes()):
            raise RuntimeError("Transfer probes differ from archive")
    else:
        write(OUTPUT, json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print("Completed", len(loss), "loss and", len(probes), "guard diagnostics")


if __name__ == "__main__":
    main()
