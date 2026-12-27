"""A previously uncollectable module must actually exercise the repaired code."""

import pytest

from backend.config import Settings
from backend.engine.remote import Proposal
from backend.graph import nodes
from backend.graph.runner import run_repair
from backend.graph.types import RunRequest
from backend.sandbox import TestResult as Outcome
from backend.sandbox import Workspace
from backend.sandbox.patch import make_diff

BROKEN = """def mode(identifier):
    if identifier <= 0:
        raise ValueError("invalid identifier")
    return {1: "classic"}.get(identifier)
"""
PARTIAL = BROKEN.replace("<=", "<")
FIXED = PARTIAL.replace("{1:", '{0: "modern", 1:')
TEST = """import pytest
from modes import mode

default = mode(0)
if default is None:
    pytest.skip("optional feature", allow_module_level=True)

def test_default():
    assert default == "modern"
"""


def repair(root, monkeypatch, *candidates, runner="python"):
    # Only candidate selection is scripted. Every baseline and verification
    # uses the real pytest subprocess, from separate copies of the project.
    source = root / "modes.py"
    source.write_text(BROKEN, encoding="utf-8")
    (root / "test_mode.py").write_text(TEST, encoding="utf-8")
    (root / "test_other.py").write_text("def test_default(): assert True\n", encoding="utf-8")
    proposals = iter(
        Proposal(make_diff(source.name, BROKEN, code), "test", source.name, "try candidate")
        for code in candidates
    )
    monkeypatch.setattr(nodes, "synthesize", lambda *args, **kwargs: next(proposals))
    events = []
    report = run_repair(
        RunRequest(
            path=str(root.resolve()),
            issue="Mode zero should default to modern.",
            max_attempts=len(candidates),
            runner=runner,
        ),
        settings=Settings(trusted=(root.resolve(),)),
        emit=events.append,
    )
    assert source.read_text(encoding="utf-8") == BROKEN
    results = [e.data for e in events if "returncode" in e.data]
    return report, results


@pytest.mark.parametrize("runner", ["langgraph", "python"])
def test_skipping_a_failed_module_never_exports_a_patch(tmp_path, monkeypatch, runner):
    report, (base, verify) = repair(tmp_path, monkeypatch, PARTIAL, runner=runner)
    assert base["returncode"] == 2
    assert base["failed"] == report.baseline_failed == ["test_mode.py"]
    assert verify["returncode"] == 0
    assert verify["skipped"] == ["test_mode.py"]
    assert verify["passed"] == ["test_other.py::test_default"]
    assert report.status == "failed" and not report.diff
    attempt = report.attempts[0]
    assert attempt.rolled_back and not attempt.passed
    assert "test_mode.py" in attempt.detail and "未覆盖" in attempt.reflection


@pytest.mark.parametrize("runner", ["langgraph", "python"])
def test_collecting_and_passing_the_original_module_restores_it(tmp_path, monkeypatch, runner):
    report, (_, skipped, recovered) = repair(tmp_path, monkeypatch, PARTIAL, FIXED, runner=runner)
    assert skipped["skipped"] == ["test_mode.py"]
    assert not recovered["skipped"]
    assert "test_mode.py::test_default" in recovered["passed"]
    assert report.status == "passed" and report.diff == make_diff("modes.py", BROKEN, FIXED)
    first, second = report.attempts
    assert first.rolled_back and not first.passed
    assert second.passed and not second.rolled_back


def test_successful_collection_still_requires_passing_assertions(tmp_path, monkeypatch):
    wrong = FIXED.replace("modern", "legacy")
    report, (_, verify) = repair(tmp_path, monkeypatch, wrong)
    assert verify["returncode"] == 1
    assert verify["failed"] == ["test_mode.py::test_default"]
    assert report.status == "failed" and not report.diff
    assert report.attempts[0].rolled_back


def test_each_failed_module_needs_its_own_passing_item(tmp_path, monkeypatch):
    (tmp_path / "test_optional.py").write_text(
        "from modes import mode\ndef test_default(value=mode(0)):\n    assert value is None\n",
        encoding="utf-8",
    )
    report, (base, verify) = repair(tmp_path, monkeypatch, PARTIAL)
    assert set(base["failed"]) == {"test_mode.py", "test_optional.py"}
    assert verify["returncode"] == 0
    assert "test_optional.py::test_default" in verify["passed"]
    assert report.status == "failed" and not report.diff


@pytest.mark.parametrize("node_id", ["", "tests"])
def test_unattributed_collection_error_stops_before_proposing_a_patch(
    tmp_path, monkeypatch, node_id
):
    outcome = Outcome(2, "collection failed", failed=[node_id])
    monkeypatch.setattr(Workspace, "run_pytest", lambda self, **kwargs: outcome)
    report, (base,) = repair(tmp_path, monkeypatch, FIXED)
    assert base["failed"] == [node_id]
    assert report.status == "error" and not report.attempts and not report.diff
