"""Re-check unique accepted patches with out-of-project acceptance tests."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .freeze import HERE, verify_suite
from .generalization import SPLITS, reference
from .run_swe_eval import fingerprint, write
from .verify_patches import verify, winners

OUTPUT = HERE / "experiments/acceptance.json"


def measure(workers: int) -> dict:
    frozen = verify_suite()
    published = json.loads(reference(None)[0].read_bytes())
    if any(published[k] != v for k, v in frozen.items()) or published[
        "source_sha256"
    ] != fingerprint(extended=True):
        raise ValueError("Supplementary tests require the matching primary experiment")
    jobs = winners(published)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        details = [
            {**row, "runs": jobs[key]}
            for key, row in zip(jobs, pool.map(verify, jobs), strict=True)
        ]
    counts = {}
    for group, keys in {**SPLITS, "all": sum(SPLITS.values(), [])}.items():
        rows = [row for row in details if row["case_id"] in keys]
        v3 = [row for row in rows if "v3/RepoPilot-Full" in row["runs"]]
        counts[group] = {
            "unique": len(rows),
            "accepted": sum(not r["failed_after"] for r in rows),
            "v3_full": len(v3),
            "v3_accepted": sum(not r["failed_after"] for r in v3),
            "v3_extra": sum(len(r["additional"]) for r in v3),
            "v3_failed_before": sum(len(r["failed_before"]) for r in v3),
            "v3_failed_after": sum(len(r["failed_after"]) for r in v3),
        }
    if verify_suite() != frozen:
        raise RuntimeError("Frozen artifacts changed during the audit")
    return {
        **frozen,
        "source_sha256": published["source_sha256"],
        "groups": counts,
        "details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 13), default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = measure(args.workers)
    print(json.dumps(data["groups"], indent=2))
    if args.check:
        if data != json.loads(OUTPUT.read_bytes())["experiment"]:
            raise RuntimeError("Extended acceptance outcomes differ from the archive")
    else:
        result = {"generated_at": datetime.now(timezone.utc).isoformat(), "experiment": data}
        write(OUTPUT, json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
