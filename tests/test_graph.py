"""Exercise the public engine against disposable projects and real pytest processes."""

from __future__ import annotations

import builtins
import json
from functools import partial
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from backend.benchmark.catalog import lookup
from backend.config import Settings
from backend.engine.context import select_context
from backend.engine.remote import ModelFailure, Proposal, complete
from backend.graph import nodes
from backend.graph.runner import run_repair
from backend.graph.types import Event, Report, RunRequest
from backend.indexer import RepoIndex
from backend.sandbox.patch import PatchError, apply_diff, make_diff

ORIGINAL = "def available(n):\n    return n < 4\n"
ACCEPTANCE = """from cinema import available

def test_last_ticket():
    assert available(4)

def test_closed():
    assert not available(5)
"""

BASE = ["INDEX_REPO", "REPRODUCE_BUG"]
ROUND = ["LOCALIZE", "PLAN_PATCH", "GENERATE_DIFF", "HITL_APPROVAL", "APPLY_AND_VERIFY"]


def local_project(path: Path, code: str = ORIGINAL, tests: str = ACCEPTANCE) -> Settings:
    (path / "cinema.py").write_text(code, encoding="utf-8")
    if tests:
        (path / "test_cinema.py").write_text(tests, encoding="utf-8")
    return Settings(trusted=(path.resolve(),))


def request(path: Path, **extra) -> RunRequest:
    return RunRequest(
        path=str(path.resolve()),
        issue="available should include the exact limit",
        version="v1",
        **extra,
    )


def steps(events: list[Event]) -> list[str]:
    return [e.node for e in events if e.kind == "enter"]


def test_custom_suite_prevents_false_success_and_is_read_only(tmp_path):
    settings = local_project(tmp_path)
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\npython_files = ["test_*.py", "*_spec.py"]\n'
    )
    spec = "def test_independent_invariant():\n    assert False\n"
    (tmp_path / "billing_spec.py").write_text(spec)
    report = run_repair(request(tmp_path), settings=settings)
    assert "billing_spec.py::test_independent_invariant" in report.baseline_failed
    assert report.status == "failed" and not report.diff and not report.export_diff
    index = RepoIndex.build(tmp_path)
    assert "billing_spec.py" in index.files
    for version in ("v1", "v2", "v3"):
        for strategy in ("Baseline-SingleFile", "SingleShot-AST", "RepoPilot-Full"):
            context = select_context(index, "billing_spec independent_invariant", strategy, version)
            assert context.snippets and all(s.path == "cinema.py" for s in context.snippets)
    source = make_diff("cinema.py", ORIGINAL, ORIGINAL.replace("<", "<="))
    tests = make_diff("billing_spec.py", spec, spec.replace("False", "True"))
    with pytest.raises(PatchError, match="read-only"):
        apply_diff(tmp_path, source + tests)
    assert (tmp_path / "cinema.py").read_text() == ORIGINAL
    assert (tmp_path / "billing_spec.py").read_text() == spec


def test_real_drivers_agree_after_regressions_and_repeated_review():
    _, root = lookup("021")
    before = {p: p.read_bytes() for p in root.glob("*.py")}
    reports: list[Report] = []
    for runner in ["langgraph", "python"]:
        events: list[Event] = []
        approvals: list[tuple[int, str]] = []

        def approve(number, diff, records=approvals):
            records.append((number, diff))
            return True

        report = run_repair(
            RunRequest(case_id="021", version="v1", runner=runner, hitl=True),
            settings=Settings(),
            emit=events.append,
            approve=approve,
        )
        reports.append(report)
        assert report.runner == runner
        assert events[0].data == {
            "execution": {
                "runner": runner,
                "engine": "local",
                "version": "v1",
                "strategy": "RepoPilot-Full",
                "hitl": True,
            }
        }
        assert report.status == "passed"
        assert steps(events) == BASE + 2 * [*ROUND, "SELF_HEAL_REFLECT"] + ROUND + ["FINAL_REPORT"]
        assert [e.seq for e in events] == list(range(1, len(events) + 1))
        assert [e.attempt for e in events if e.kind == "approval"] == [1, 2, 3]
        assert [e.elapsed_ms for e in events] == sorted(e.elapsed_ms for e in events)
        assert events[-1].kind == "result"
        assert events[-1].data["report"] == report.model_dump()
        assert {e.attempt for e in events if e.kind == "line"} == {0, 1, 2, 3}
        assert approvals == [(a.number, a.diff) for a in report.attempts]
        first, second, final = report.attempts
        for failed in (first, second):
            assert failed.applied and failed.syntax_ok and not failed.passed
            assert failed.rolled_back and failed.regressions and failed.reflection
            assert set(failed.regressions) <= set(report.baseline_passed)
        assert final.passed and not final.rolled_back and not final.regressions
        assert report.diff == final.diff
        assert len({a.diff for a in report.attempts}) == 3
        assert {p: p.read_bytes() for p in root.glob("*.py")} == before
    assert [a.diff for a in reports[0].attempts] == [a.diff for a in reports[1].attempts]


@pytest.mark.parametrize("strategy", ["Baseline-SingleFile", "SingleShot-AST", "RepoPilot-Full"])
def test_strategy_and_fuse_control_feedback(strategy):
    events: list[Event] = []
    report = run_repair(
        RunRequest(case_id="021", version="v1", strategy=strategy, max_attempts=2, runner="python"),
        settings=Settings(),
        emit=events.append,
    )
    limit = 2 if strategy == "RepoPilot-Full" else 1
    assert len(report.attempts) == limit
    assert report.status == "failed" and not report.diff
    assert all(a.rolled_back for a in report.attempts)
    assert steps(events).count("LOCALIZE") == limit
    assert steps(events).count("SELF_HEAL_REFLECT") == (limit if limit > 1 else 0)


@pytest.mark.parametrize(
    ("code", "tests", "status"),
    [
        (ORIGINAL.replace("<", "<="), ACCEPTANCE, "clean"),
        (ORIGINAL, "", "error"),
        (ORIGINAL, "import pytest\ndef test_x(): pytest.skip('unavailable')\n", "error"),
        (ORIGINAL, "def test_late():\n    while True:\n        pass\n", "error"),
    ],
)
def test_no_repair_without_failing_baseline(tmp_path, code, tests, status):
    settings = local_project(tmp_path, code, tests)
    events: list[Event] = []
    hang = "while True" in tests
    report = run_repair(
        request(tmp_path, timeout=0.5 if hang else 10), settings=settings, emit=events.append
    )
    assert report.status == status
    assert not report.attempts and not report.diff
    assert steps(events) == [*BASE, "FINAL_REPORT"]
    assert any(e.data.get("timed_out") for e in events) is hang


def test_unseen_repo_auto_selects_local_and_uses_only_a_copy(tmp_path):
    settings = local_project(tmp_path)
    report = run_repair(request(tmp_path, engine="auto"), settings=settings)
    assert report.runner == "langgraph" and report.engine == "local"
    assert report.status == "passed" and len(report.attempts) == 1
    assert "沙箱收集" in report.summary and "CI" in report.summary
    assert report.baseline_failed == ["test_cinema.py::test_last_ticket"]
    assert report.baseline_passed == ["test_cinema.py::test_closed"]
    assert "n <= 4" in report.diff
    assert (tmp_path / "cinema.py").read_text(encoding="utf-8") == ORIGINAL
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cinema.py", "test_cinema.py"]


def test_no_candidates_is_a_valid_unsolved_result(tmp_path):
    settings = local_project(tmp_path, "def available(n):\n    return False\n")
    report = run_repair(request(tmp_path, runner="python"), settings=settings)
    assert report.status == "failed" and not report.attempts and not report.diff
    assert report.baseline_failed and report.baseline_passed


@pytest.mark.parametrize("approve", [None, lambda n, diff: False])
def test_review_fails_closed_without_approval(tmp_path, approve):
    settings = local_project(tmp_path)
    events: list[Event] = []
    report = run_repair(
        request(tmp_path, hitl=True), settings=settings, approve=approve, emit=events.append
    )
    assert report.status == "rejected" and not report.diff
    assert not report.attempts[0].applied
    assert "APPLY_AND_VERIFY" not in steps(events)
    assert any(e.kind == "approval" for e in events)


def test_cancellation_while_waiting_beats_a_late_approval(tmp_path):
    settings = local_project(tmp_path)
    cancelled = False

    def approve(number, diff):
        nonlocal cancelled
        cancelled = True
        return True

    report = run_repair(
        request(tmp_path, hitl=True),
        settings=settings,
        approve=approve,
        cancelled=lambda: cancelled,
    )
    assert report.status == "cancelled"
    assert not report.attempts[0].applied and not report.diff


def test_automatic_fallback_is_limited_to_missing_dependency(tmp_path, monkeypatch):
    settings = local_project(tmp_path)
    original_import = builtins.__import__

    def missing(name, *args, **kwargs):
        if name == "langgraph":
            raise ImportError("test: no graph runtime")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    report = run_repair(request(tmp_path, runner="auto"), settings=settings, cancelled=lambda: True)
    assert report.runner == "python" and report.status == "cancelled"
    with pytest.raises(ImportError, match="no graph runtime"):
        run_repair(request(tmp_path, runner="langgraph"), settings=settings)


def test_no_second_run_after_a_node_exception(tmp_path, monkeypatch):
    settings = local_project(tmp_path)

    def fail(*args, evidence=""):
        raise RuntimeError("synthesis unavailable")

    events: list[Event] = []
    monkeypatch.setattr(nodes, "synthesize", fail)
    with pytest.raises(RuntimeError, match="synthesis unavailable"):
        run_repair(request(tmp_path, runner="auto"), settings=settings, emit=events.append)
    assert steps(events).count("REPRODUCE_BUG") == 1


@pytest.mark.parametrize(
    ("replacement", "expected_applied", "expected_regression"),
    [
        ("n <<< 4", True, False),
        ("True", True, True),
        ("unparseable patch", False, False),
    ],
)
def test_bad_proposal_is_never_accepted_and_retry_uses_pristine_snapshot(
    tmp_path,
    monkeypatch,
    replacement,
    expected_applied,
    expected_regression,
):
    local_project(tmp_path)
    settings = Settings(trusted=(tmp_path.resolve(),), api_key="mock-only")
    feedback = []
    bad = (
        make_diff("cinema.py", ORIGINAL, ORIGINAL.replace("n < 4", replacement))
        if expected_applied
        else replacement
    )
    good = make_diff("cinema.py", ORIGINAL, ORIGINAL.replace("<", "<="))

    def propose(settings, context, issue, previous):
        feedback.append(previous)
        assert "n < 4" in context.text
        return Proposal(bad if len(feedback) == 1 else good, "mock", "cinema.py", "try edit")

    monkeypatch.setattr(nodes, "complete", propose)
    report = run_repair(request(tmp_path, engine="auto"), settings=settings)
    assert report.status == "passed" and report.engine == "remote"
    first, second = report.attempts
    assert not first.passed
    assert first.applied is expected_applied and first.rolled_back is expected_applied
    assert bool(first.regressions) is expected_regression
    assert first.reflection and feedback[0] == "" and bad in feedback[1]
    assert second.passed and second.syntax_ok and report.diff == good
    assert (tmp_path / "cinema.py").read_text(encoding="utf-8") == ORIGINAL


@pytest.mark.parametrize("skip", ["closed", "last_ticket"])
def test_skipping_former_tests_does_not_count_as_a_fix(tmp_path, monkeypatch, skip):
    local_project(tmp_path)
    settings = Settings(trusted=(tmp_path.resolve(),), api_key="mock-only")
    n = 4 if skip == "last_ticket" else 5
    edited = (
        "def available(n):\n    import pytest\n"
        f"    if n == {n}:\n        pytest.skip('cannot verify')\n    return n <= 4\n"
    )
    diff = make_diff("cinema.py", ORIGINAL, edited)
    monkeypatch.setattr(
        nodes, "complete", lambda *args: Proposal(diff, "mock", "cinema.py", "test")
    )
    events: list[Event] = []
    report = run_repair(
        request(tmp_path, engine="remote", max_attempts=1), settings=settings, emit=events.append
    )
    verify = next(e for e in events if e.node == "APPLY_AND_VERIFY" and "returncode" in e.data)
    assert verify.data["returncode"] == 0 and verify.data["skipped"]
    assert report.status == "failed" and not report.diff
    assert report.attempts[0].rolled_back
    assert bool(report.attempts[0].regressions) is (skip == "closed")


def test_explicit_model_failure_ends_the_run_without_an_implicit_local_attempt(
    tmp_path, monkeypatch
):
    local_project(tmp_path)
    settings = Settings(trusted=(tmp_path.resolve(),), api_key="mock-only")

    def fail(*args):
        raise ModelFailure("Model HTTP 429")

    monkeypatch.setattr(nodes, "complete", fail)
    report = run_repair(request(tmp_path, engine="remote"), settings=settings)
    assert report.status == "error" and report.summary == "Model HTTP 429"
    assert not report.attempts and not report.diff


def test_remote_transport_receives_only_production_context_then_real_pytest_feedback(
    tmp_path, monkeypatch
):
    local_project(tmp_path, tests=ACCEPTANCE + "\n# acceptance-suite-marker\n")
    settings = Settings(trusted=(tmp_path.resolve(),), api_key="mock-only")
    prompts = []
    bad = make_diff("cinema.py", ORIGINAL, ORIGINAL.replace("n < 4", "True"))
    good = make_diff("cinema.py", ORIGINAL, ORIGINAL.replace("n < 4", "n <= 4"))

    def handler(req):
        body = json.loads(req.content)
        prompts.append(json.loads(body["messages"][1]["content"]))
        reply = bad if len(prompts) == 1 else good
        return httpx.Response(200, json={"choices": [{"message": {"content": reply}}]})

    monkeypatch.setattr(
        nodes, "complete", partial(complete, transport=httpx.MockTransport(handler))
    )
    report = run_repair(request(tmp_path, engine="remote"), settings=settings)
    assert report.status == "passed" and report.diff == good
    assert len(prompts) == 2
    assert not prompts[0]["previous_attempt"]
    assert "acceptance-suite-marker" not in json.dumps(prompts)
    assert report.attempts[0].regressions == ["test_cinema.py::test_closed"]
    assert bad in prompts[1]["previous_attempt"]
    assert report.attempts[0].reflection in prompts[1]["previous_attempt"]


@pytest.mark.parametrize("runner", ["langgraph", "python"])
def test_full_retry_budget_survives_five_malformed_diffs(tmp_path, monkeypatch, runner):
    local_project(tmp_path)
    settings = Settings(trusted=(tmp_path.resolve(),), api_key="mock-only")
    attempts = []

    def invalid(*args):
        attempts.append(len(attempts) + 1)
        return Proposal(f"invalid diff {attempts[-1]}", "mock", "cinema.py", "test")

    monkeypatch.setattr(nodes, "complete", invalid)
    report = run_repair(
        request(tmp_path, engine="remote", runner=runner, max_attempts=5), settings=settings
    )
    assert report.status == "failed" and not report.diff
    assert [a.number for a in report.attempts] == attempts == [1, 2, 3, 4, 5]
    assert all(not a.applied and not a.syntax_ok for a in report.attempts)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"path": "foo"},
        {"path": "foo", "issue": "   "},
        {"case_id": "000", "path": "foo", "issue": "bar"},
        {"case_id": "1234"},
        {"case_id": "../"},
        {"case_id": "001", "api_key": "ignored"},
        {"case_id": "001", "timeout": 0},
        {"case_id": "001", "timeout": float("inf")},
        {"case_id": "001", "max_attempts": 0},
        {"case_id": "001", "max_attempts": 6},
        {"case_id": "001", "strategy": "unknown"},
        {"case_id": "001", "engine": "custom"},
        {"case_id": "001", "runner": "shell"},
        {"case_id": "001", "version": "unknown"},
        {"path": "foo", "issue": "a" * 2001},
    ],
)
def test_bad_requests_fail_before_workspace_creation(payload):
    with pytest.raises(ValidationError):
        RunRequest.model_validate(payload)


def test_disallowed_sources_and_missing_credentials_are_rejected(tmp_path):
    with pytest.raises(ValueError):
        run_repair(request(tmp_path), settings=Settings())
    with pytest.raises(ValueError):
        run_repair(RunRequest(case_id="999"), settings=Settings())
    with pytest.raises(ValueError, match="REPOPILOT_API_KEY"):
        run_repair(RunRequest(case_id="001", engine="remote"), settings=Settings())
