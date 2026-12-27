"""All control arms must retain the same input corpus, run budget and outcome accounting."""

import json
from pathlib import Path

import pytest

from backend.benchmark.controls import ARMS, project, trial
from backend.benchmark.metrics import aggregate
from backend.benchmark.run_swe_eval import check, fingerprint
from backend.graph.types import Report

HERE = Path(__file__).resolve().parents[1] / "backend/benchmark"


def test_control_arms_share_baselines_and_are_recomputable():
    controls = json.loads((HERE / "controls.json").read_bytes())
    main = json.loads((HERE / "results.json").read_bytes())["versions"]["v2"]["runs"]
    assert controls["source_sha256"] == fingerprint()
    assert controls["arms"].keys() == ARMS.keys()
    for label, arm in controls["arms"].items():
        assert arm["runs"].keys() == main.keys()
        records = []
        for key, row in arm["runs"].items():
            expected = Report.model_validate(main[key]["RepoPilot-Full"])
            if label == "reference":
                assert row == project(expected)
            assert row["baseline_passed"] == expected.baseline_passed
            assert row["baseline_failed"] == expected.baseline_failed
            assert len(row["attempts"]) <= 3
            record = Report.model_validate({**expected.model_dump(), **row})
            assert (record.status == "passed") == any(a.passed for a in record.attempts)
            records.append(record)
        assert aggregate(records) == arm["metrics"]


def test_invalid_experiment_is_not_silently_promoted():
    with pytest.raises(ValueError):
        trial("001", "nonexistent")


@pytest.mark.parametrize("field", ["status", "attempt", "source_sha256", "metrics"])
def test_check_rejects_changed_evidence(field):
    raw = (HERE / "results.json").read_bytes()
    result, original = json.loads(raw), json.loads(raw)
    report = result["versions"]["v2"]["runs"]["001"]["RepoPilot-Full"]
    if field == "attempt":
        report["attempts"][0]["rule"] = "changed"
    elif field == "status":
        report["status"] = "invalid"
    elif field == "metrics":
        result["versions"]["v2"]["metrics"]["RepoPilot-Full"]["solved"] += 1
    else:
        result["source_sha256"] = "different"
    with pytest.raises(RuntimeError):
        check(result, original)
