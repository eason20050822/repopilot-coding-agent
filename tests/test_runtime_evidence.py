"""A new Python evaluation model must not silently change solver decisions."""

import json
import sys
from pathlib import Path

import pytest

from backend.benchmark.controls import ARMS, project
from backend.benchmark.metrics import aggregate, summarize
from backend.benchmark.run_swe_eval import check, fingerprint, reference_dir, sanitize
from backend.graph.types import Report

ROOT = Path(__file__).resolve().parents[1] / "backend/benchmark"
ALT = ROOT / "references/3.14"


def test_detail_tail_does_not_expose_partial_interpreter_prefix():
    tail = r"ject\.local\random\Lib\asyncio\runners.py:205: in run"
    assert sanitize(tail) == "<stdlib>/asyncio/runners.py:205: in run"
    assert sanitize("registry.local:5000/api") == "registry.local:5000/api"


def test_reference_is_explicit_and_versioned(tmp_path):
    assert reference_dir(tmp_path) == tmp_path / "backend/benchmark"
    assert reference_dir(None) == (ALT if sys.version_info[:2] == (3, 14) else ROOT)


def test_independent_interpreter_archive_reuses_the_same_patches():
    reference = json.loads((ROOT / "results.json").read_bytes())
    fresh = json.loads((ALT / "results.json").read_bytes())
    assert fresh["environment"]["Python"].startswith("3.14.")
    assert fresh["source_sha256"] == reference["source_sha256"] == fingerprint()
    assert fresh["cases"] == reference["cases"]
    changed = []
    for v, experiment in fresh["versions"].items():
        assert experiment["metrics"] == summarize(experiment["runs"])
        for case_id, records in experiment["runs"].items():
            for strategy, row in records.items():
                other = reference["versions"][v]["runs"][case_id][strategy]
                for field in ("status", "baseline_passed", "baseline_failed", "diff"):
                    assert row[field] == other[field]
                for new, old in zip(row["attempts"], other["attempts"], strict=True):
                    for key in ("diff", "passed", "applied", "rolled_back", "rule", "target"):
                        assert new[key] == old[key]
                    if new["regressions"] != old["regressions"]:
                        changed.append((v, case_id, new["number"]))
                        assert not new["regressions"] and len(old["regressions"]) == 3
    assert len(changed) == 9
    assert set(changed) == {("v1", "019", 1), ("v1", "029", 1), ("v2", "029", 1)}
    # Comparing to the wrong runtime must still fail; no test-id exclusions.
    with pytest.raises(RuntimeError, match="failures changed"):
        check(fresh, reference)


def test_alternate_controls_use_the_matching_main_experiment():
    controls = json.loads((ALT / "controls.json").read_bytes())
    result = json.loads((ALT / "results.json").read_bytes())
    main = result["versions"]["v2"]["runs"]
    assert controls["python"] == result["environment"]["Python"]
    assert controls["source_sha256"] == result["source_sha256"]
    assert controls["arms"].keys() == ARMS.keys()
    for name, arm in controls["arms"].items():
        reports = []
        assert arm["runs"].keys() == main.keys()
        for key, row in arm["runs"].items():
            original = main[key]["RepoPilot-Full"]
            if name == "reference":
                assert row == project(Report.model_validate(original))
            reports.append(Report.model_validate({**original, **row}))
        assert aggregate(reports) == arm["metrics"]
