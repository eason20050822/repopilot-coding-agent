"""Reproduce untouched, post-freeze input failures. No repair inference is run here."""

from __future__ import annotations

import argparse
import json
import platform
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from backend.indexer import RepoIndex
from backend.sandbox import Workspace
from backend.sandbox.collection import production

from .catalog import lookup
from .freeze import HERE, SEAL, blind_manifest, verify_solver
from .generalization import SPLITS, validate_design
from .localization import annotations
from .verify_patches import EXTRA, observed


def check_case(case_id: str) -> dict:
    _, directory = lookup(case_id)
    label = annotations("blind_locations")[case_id]
    index = RepoIndex.build(directory, version="v3")
    if (
        len(index.candidate_files) < 2
        or index.warnings
        or not label["why"].strip()
        or label["target"]
        not in {s.id for s in index.symbols if production(s.path) and s.kind != "class"}
    ):
        raise ValueError(f"{case_id} invalid structure, AST or location label")
    tests = (HERE / "acceptance" / f"test_{case_id}.py").read_bytes()
    with Workspace(directory) as ws:
        initial = ws.run_pytest(timeout=30)
        primary = observed(initial, case_id)
        if not initial.failed or not initial.passed:
            raise ValueError(f"{case_id} must contain passing and failing tests")
        with (ws.root / EXTRA).open("xb") as stream:
            stream.write(tests)
        second = ws.run_pytest(timeout=30)
        observed_all = observed(second, case_id)
        extras = {v for v in observed_all if v.startswith(EXTRA + "::")}
        if (
            not extras
            or primary != observed_all - extras
            or set(second.failed) - extras != set(initial.failed)
        ):
            raise RuntimeError(f"{case_id} inconsistent baseline after adding external checks")
        return {
            "baseline_failed": sorted(initial.failed),
            "baseline_passed": sorted(initial.passed),
            "extra": sorted(extras),
            "failed_before": sorted(extras.intersection(second.failed)),
        }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", metavar="FREEZE_COMMIT", help="Write a one-time input seal")
    parser.add_argument("--workers", type=int, choices=range(1, 13), default=4)
    args = parser.parse_args()
    if args.register and (not re.fullmatch(r"[0-9a-f]{40}", args.register) or SEAL.exists()):
        parser.error("Supply the full solver commit before the first registration only")
    frozen = verify_solver()
    validate_design()
    corpus = blind_manifest()
    ids = SPLITS["blind"]
    if set(ids) != annotations("blind_locations").keys():
        raise RuntimeError("All blind cases need exactly one target")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = dict(zip(ids, pool.map(check_case, ids), strict=True))
    if blind_manifest() != corpus or verify_solver() != frozen:
        raise RuntimeError("Inputs changed during preflight")
    print(len(rows), "projects", {k: sum(len(r[k]) for r in rows.values()) for k in rows[ids[0]]})
    data = {"solver_sha256": frozen, "corpus": corpus, "baseline": rows}
    if args.register:
        data.update(
            freeze_commit=args.register,
            python=platform.python_version(),
            registered_at=datetime.now(timezone.utc).isoformat(),
        )
        with SEAL.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
    elif SEAL.exists():
        registered = json.loads(SEAL.read_bytes())
        if any(registered[k] != v for k, v in data.items()):
            raise RuntimeError("Recorded blind corpus, solver or pytest outcomes differ")
        print("Matched the registered blind baselines.")


if __name__ == "__main__":
    main()
