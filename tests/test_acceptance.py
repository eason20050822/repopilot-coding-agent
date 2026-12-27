"""The extra acceptance suite is independent of the solver and benchmark fixtures."""

import json

import pytest

from backend.benchmark.verify_patches import (
    EXTRA,
    HERE,
    OUTPUT,
    digest,
    fingerprint,
    observed,
    winners,
)
from backend.sandbox import TestResult as Outcome


def test_audit_binds_each_successful_diff_to_its_extra_tests():
    result = json.loads((HERE / "results.json").read_bytes())
    audit = json.loads(OUTPUT.read_bytes())
    assert audit["source_sha256"] == result["source_sha256"] == fingerprint()
    jobs = winners(result)
    rows = audit["details"]
    assert len(rows) == audit["patches"] == len(jobs)
    assert audit["passed"] == sum(not row["failed_after"] for row in rows)
    for (case_id, diff), row in zip(jobs, rows, strict=True):
        assert row["case_id"] == case_id
        assert row["diff_sha256"] == digest(diff)
        assert row["runs"] == jobs[case_id, diff]
        extra = HERE / "acceptance" / f"test_{case_id}.py"
        assert row["extra_sha256"] == digest(extra.read_text(encoding="utf-8"))
        assert row["original_count"] > 0 and row["additional"]
        assert all(test.startswith(EXTRA + "::") for test in row["additional"])
        assert set(row["failed_after"]) <= set(row["additional"])
        assert set(row["failed_before"]) <= set(row["additional"])
    assert audit["extra_tests"] == sum(len(row["additional"]) for row in rows)
    for metric in ("failed_before", "failed_after"):
        assert audit[metric] == sum(len(row[metric]) for row in rows)


@pytest.mark.parametrize(
    "result",
    [
        Outcome(0, "", passed=["test.py::a"], skipped=["test.py::b"]),
        Outcome(0, "", passed=[]),
        Outcome(1, "", failed=["test_bad_module.py"]),
        Outcome(-1, "", timed_out=True),
    ],
)
def test_broken_extra_suite_cannot_be_counted_as_evidence(result):
    with pytest.raises(RuntimeError):
        observed(result, "000")
