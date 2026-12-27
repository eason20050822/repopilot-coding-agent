"""Corrupt one field at a time without rerunning the full benchmark."""

import json
from copy import deepcopy

import pytest

from backend.benchmark.metrics import summarize
from backend.benchmark.run_swe_eval import check
from backend.config import PROJECT


@pytest.fixture(scope="module")
def published():
    # Keep one real regression followed by a successful second attempt.
    reference = json.loads((PROJECT / "backend/benchmark/results.json").read_bytes())
    reference["cases"] = [case for case in reference["cases"] if case["id"] == "021"]
    for experiment in reference["versions"].values():
        experiment["runs"] = {"021": experiment["runs"]["021"]}
        experiment["metrics"] = summarize(experiment["runs"])
    return reference


@pytest.fixture
def fresh(published):
    return deepcopy(published)


def full(result):
    return result["versions"]["v2"]["runs"]["021"]["RepoPilot-Full"]


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_single_version_is_allowed_only_when_selected(fresh, published, version):
    fresh["versions"] = {version: fresh["versions"][version]}
    check(fresh, published, versions=[version])
    with pytest.raises(RuntimeError, match="versions"):
        check(fresh, published)


@pytest.mark.parametrize("edit", ["manifest", "empty", "missing", "extra", "strategy", "unknown"])
def test_stale_metrics_cannot_conceal_a_partial_matrix(fresh, published, edit):
    runs = fresh["versions"]["v2"]["runs"]
    if edit == "manifest":
        fresh["cases"][0]["issue"] = "different bug"
    elif edit == "empty":
        fresh["versions"].clear()
    elif edit == "missing":
        runs.pop("021")
    elif edit == "extra":
        runs["999"] = runs["021"]
    elif edit == "strategy":
        runs["021"].pop("SingleShot-AST")
    elif edit == "unknown":
        runs["021"]["extra"] = full(fresh)
    with pytest.raises(RuntimeError, match="manifest|versions|strategy"):
        check(fresh, published)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("strategy", "SingleShot-AST"),
        ("version", "v1"),
        ("engine", "remote"),
        ("runner", "python"),
        ("baseline_passed", []),
        ("baseline_failed", []),
        ("full_tokens", -1),
        ("context_tokens", -1),
        ("diff", "other patch"),
    ],
)
def test_changed_run_identity_or_output_is_located(fresh, published, field, value):
    full(fresh)[field] = value
    with pytest.raises(RuntimeError, match=f"v2/021/RepoPilot-Full: {field}"):
        check(fresh, published)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("number", 2),
        ("number", True),  # True == 1 in Python
        ("target", "another.py"),
        ("rule", "different"),
        ("diff", "different"),
        ("applied", False),
        ("rolled_back", False),
        ("failures", []),
        ("regressions", []),
        ("syntax_ok", False),
        ("passed", True),
    ],
)
def test_even_a_discarded_patch_is_audited(fresh, published, field, value):
    full(fresh)["attempts"][0][field] = value
    with pytest.raises(RuntimeError, match=f"v2/021/RepoPilot-Full/attempt 1: {field}"):
        check(fresh, published)


def test_missing_attempt_or_field_fails_with_a_diagnostic(fresh, published):
    attempts = full(fresh)["attempts"]
    attempts[1].pop("failures")
    with pytest.raises(RuntimeError, match="attempt 2: missing failures"):
        check(fresh, published)
    attempts.pop()
    with pytest.raises(RuntimeError, match="attempt count"):
        check(fresh, published)


def test_timing_machine_paths_and_traceback_format_are_not_decisions(fresh, published):
    fresh["generated_at"] = "different timestamp"
    fresh["environment"] = {"OS": "another platform"}
    run = full(fresh)
    run["duration_ms"] += 5000
    run["attempts"][0].update(detail="File /tmp/new/source.py", reflection="different traceback")
    check(fresh, published)
