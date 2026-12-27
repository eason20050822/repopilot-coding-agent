"""Verify scoring denominators and fail-closed evaluation, without spawning pytest workers."""

import json
from pathlib import Path

import pytest

from backend.benchmark import catalog, run_swe_eval
from backend.benchmark.metrics import aggregate
from backend.graph.types import STRATEGIES, Attempt, Event, Report


def sample(*attempts: Attempt, full: int = 100, context: int = 50) -> Report:
    return Report(
        status="passed" if attempts and attempts[-1].passed else "failed",
        summary="example",
        strategy=STRATEGIES[-1],
        version="v1",
        runner="langgraph",
        engine="local",
        baseline_passed=["test_a.py::test_ok"],
        baseline_failed=["test_a.py::test_bug"],
        attempts=list(attempts),
        full_tokens=full,
        context_tokens=context,
        duration_ms=10,
    )


def test_case_and_patch_denominators_are_distinct():
    records = [
        sample(Attempt(number=1, passed=True, syntax_ok=True)),
        sample(
            Attempt(number=1, syntax_ok=True, regressions=["first", "second"]),
            Attempt(number=2, syntax_ok=True, regressions=["first"]),
            Attempt(number=3, syntax_ok=True, passed=True),
            full=1000,
            context=100,
        ),
        sample(Attempt(number=1, syntax_ok=False), full=100, context=120),
        sample(full=0, context=0),
    ]
    m = aggregate(records)
    assert (m["total"], m["proposed"], m["regressions"]) == (4, 5, 1)
    assert (m["solved_first"], m["solved"]) == (1, 2)
    assert (m["pass1"], m["pass3"], m["regression_rate"]) == (25, 50, 25)
    assert (m["avg_attempts"], m["syntax_rate"]) == (1.25, 80)
    # Per-repo mean over nonempty contexts. A verbose patch context can cost extra.
    assert m["token_saving"] == 40


def test_success_after_third_attempt_does_not_inflate_pass_at_three():
    attempts = [Attempt(number=n, syntax_ok=True, passed=n == 4) for n in range(1, 5)]
    m = aggregate([sample(*attempts)])
    assert m["pass3"] == m["pass1"] == 0
    assert m["avg_attempts"] == 4


def test_empty_corpus_and_abstention_are_different():
    with pytest.raises(ValueError):
        aggregate([])
    m = aggregate([sample(full=0, context=0)])
    assert m["total"] == 1
    for key in ("syntax_rate", "token_saving", "pass1", "pass3", "avg_attempts", "regression_rate"):
        assert m[key] == 0


@pytest.mark.parametrize("problem", ["infrastructure", "no_failure", "no_control", "timeout"])
def test_invalid_baseline_is_never_counted_as_a_wrong_answer(monkeypatch, problem):
    def run(request, *, settings, emit):
        assert request.engine == "local" and request.runner == "langgraph"
        report = sample()
        if problem == "infrastructure":
            report.status = "error"
        elif problem == "no_failure":
            report.baseline_failed = []
        elif problem == "no_control":
            report.baseline_passed = []
        else:
            emit(
                Event(
                    seq=1,
                    node="APPLY_AND_VERIFY",
                    kind="info",
                    attempt=1,
                    message="timeout",
                    elapsed_ms=15,
                    data={"timed_out": True},
                )
            )
        return report

    monkeypatch.setattr(run_swe_eval, "run_repair", run)
    with pytest.raises(RuntimeError):
        run_swe_eval._one(("v1", "001", STRATEGIES[-1]))


def test_all_strategies_must_have_the_same_baseline(monkeypatch):
    def run(job):
        report = sample()
        if job[-1] == STRATEGIES[-1]:
            report.baseline_passed.append("test_a.py::test_inconsistent")
        return report.model_dump(), []

    monkeypatch.setattr(run_swe_eval, "_one", run)
    with pytest.raises(RuntimeError, match="[Ii]nconsistent"):
        run_swe_eval.evaluate(["v1"], workers=1)


def test_duplicate_case_identifiers_fail_instead_of_overwriting(tmp_path, monkeypatch):
    case = next(iter(catalog.catalog().values()))[0]
    for suffix in ("alpha", "beta"):
        folder = tmp_path / f"{case.id}_{suffix}"
        folder.mkdir()
        (folder / "case.json").write_text(case.model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(catalog, "REPOS", tmp_path)
    with pytest.raises(ValueError):
        catalog.catalog()


def test_fixture_fingerprint_is_content_sensitive_and_checkout_independent(tmp_path, monkeypatch):
    monkeypatch.setattr(run_swe_eval, "REPOS", tmp_path)
    source = tmp_path / "example.py"
    source.write_bytes(b"pass\r\n")
    original = run_swe_eval.fingerprint()
    source.write_bytes(b"pass\n")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__/example.pyc").write_bytes(b"ignore")
    assert run_swe_eval.fingerprint() == original
    source.write_bytes(b"return\n")
    assert run_swe_eval.fingerprint() != original
    changed = run_swe_eval.fingerprint()
    (tmp_path / "case.json").write_text(json.dumps({"issue": "changed"}), encoding="utf-8")
    assert run_swe_eval.fingerprint() != changed


@pytest.mark.parametrize(
    "prefix", [r"C:\Users\someone\work", "/home/someone/work", "/Users/someone"]
)
def test_export_normalizes_tracebacks_and_preserves_basename(prefix):
    frame = f'File "{prefix}/module.py", line 4, in run\n<object at 0x12345678>'
    clean = run_swe_eval.sanitize(frame)
    assert "module.py" in clean and "line 4" in clean
    assert "someone" not in clean and "12345678" not in clean


def test_write_preserves_utf8_and_replaces_previous_output(tmp_path: Path):
    path = tmp_path / "nested" / "report.md"
    run_swe_eval.write(path, "obsolete")
    run_swe_eval.write(path, "修复\n")
    assert path.read_bytes() == "修复\n".encode()
    assert list(path.parent.iterdir()) == [path]
