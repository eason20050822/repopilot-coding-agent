"""Check that evaluation labels cannot become v3 repair features."""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path

import pytest

from backend.config import Settings
from backend.engine.context import Context, Slice, select_context
from backend.engine.feedback import analyze
from backend.engine.local import synthesize
from backend.engine.v3 import search
from backend.graph.runner import run_repair
from backend.graph.types import RunRequest
from backend.indexer import RepoIndex
from backend.sandbox import Workspace
from backend.sandbox.runner import _read_spectrum


def sample(root: Path):
    (root / "pytest.ini").write_text("[pytest]\npython_files = check_*.py\n")
    (root / "measure.py").write_text(
        "def near(x):\n    for _ in range(30):\n        x = x + 0\n    return x < 3\n"
    )
    (root / "check_lab.py").write_text(
        "from measure import near\n"
        "def test_secret_alpha():\n    assert near(3)\n"
        "def test_secret_beta():\n    assert near(1)\n"
        "def test_irrelevant():\n    assert True\n"
    )
    (root / "test_conventional.py").write_text("def answer_key(): return 123\n")
    (root / "conftest.py").write_text("def metadata(): return 'private'\n")
    return RepoIndex.build(root, version="v3")


def test_production_trace_has_no_test_code_locals_or_trip_counts(tmp_path):
    index = sample(tmp_path)
    assert index.candidate_files.keys() == {"measure.py"}
    with Workspace(tmp_path) as ws:
        result = ws.run_pytest(trace_files=tuple(index.candidate_files))
        assert result.returncode == 1 and len(result.passed) == 2
        assert result.spectrum == {"measure.py": {2: (1, 1), 3: (1, 1), 4: (1, 1)}}
        assert not ws.run_pytest().spectrum
    evidence = analyze(result.output, result.failed, [], "v3", files=index.candidate_files)
    assert "secret" not in evidence.query and "check_lab" not in evidence.query


def test_partial_trace_falls_back_to_lexical_ranking(tmp_path):
    path = tmp_path / "truncated"
    path.write_bytes(b'{"x.py": {"3": [2,')
    assert _read_spectrum(path, ("x.py",)) == {}


@pytest.mark.parametrize("runner", ["python", "langgraph"])
def test_no_dataset_or_test_source_crosses_synthesis_boundary(tmp_path, monkeypatch, runner):
    sample(tmp_path)
    actual = search.propose
    calls = []

    def instrument(files, context, issue, evidence, tried, history):
        assert files.keys() == {"measure.py"}
        assert not any(
            token in str((files, context, evidence, history))
            for token in ["test_secret", "test_irrelevant", "check_lab", "answer_key"]
        )
        calls.append(1)
        return actual(files, context, issue, evidence, tried, history)

    monkeypatch.setattr(search, "propose", instrument)
    events = []
    req = RunRequest(
        path=str(tmp_path), issue="include the exact limit", runner=runner, version="v3"
    )
    report = run_repair(req, settings=Settings(trusted=(tmp_path,)), emit=events.append)
    assert report.status == "passed"
    assert len(calls) == len(report.attempts) == 1
    tests = [e for e in events if "returncode" in e.data]
    assert len(tests) == 1 + len(report.attempts)
    detail = next(e.data["candidates"] for e in events if "candidates" in e.data)
    assert detail[0]["rule"] == "boundary"
    assert detail[0]["failed_hits"] == detail[0]["passed_hits"] == 1
    assert "x < 3" in (tmp_path / "measure.py").read_text()


def test_even_a_manually_forged_slice_cannot_target_a_custom_test(tmp_path):
    index = sample(tmp_path)
    for name in ("test_conventional.py", "check_lab.py", "conftest.py"):
        slice_ = Slice(name, 1, "", index.files[name])
        assert synthesize(index, Context((slice_,), 0), "", "v3", ()) is None


def test_v3_module_tree_has_no_benchmark_or_test_access():
    root = Path(search.__file__).parent
    for path in root.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, (ast.ImportFrom, ast.Import)):
                assert not any(
                    part in ast.unparse(node)
                    for part in (
                        "benchmark",
                        "catalog",
                        "pytest",
                        "pathlib",
                        "subprocess",
                        "requests",
                        "httpx",
                    )
                )
            if isinstance(node, ast.Call):
                assert ast.unparse(node.func) not in {"open", "exec", "eval", "__import__"}


def test_receiver_type_from_constructor_or_annotation_but_not_conflicting_writes(tmp_path):
    (tmp_path / "engine.py").write_text("class Motor:\n    def step(self): return 4\n")
    code = """
        from engine import Motor as Device
        class Board:
            def __init__(self, primary: 'Device'):
                self.left = primary
                self.right = Device()
            def run(self):
                self.left.step()
                self.right.step()
    """
    target = tmp_path / "control.py"
    target.write_text(textwrap.dedent(code))

    def links():
        return [
            c.line
            for c in RepoIndex.build(tmp_path, version="v3").calls
            if c.target == "engine.py:Motor.step"
        ]

    assert links() == [8, 9]
    target.write_text(textwrap.dedent(code) + "    def clear(self): self.left = None\n")
    assert links() == [9]


def test_one_search_budget_when_no_plan_and_no_stale_candidate(tmp_path):
    (tmp_path / "base.py").write_text("".join(f"def fn{i}():\n    return {i}\n" for i in range(14)))
    (tmp_path / "test_a.py").write_text(
        "from base import fn0\ndef test_x(): assert fn0() == 1\ndef test_y(): assert fn0() >= 0\n"
    )
    for strategy, bound in [("SingleShot-AST", 1), ("RepoPilot-Full", 3)]:
        events = []
        report = run_repair(
            RunRequest(
                path=str(tmp_path), issue="one", strategy=strategy, version="v3", runner="langgraph"
            ),
            settings=Settings(trusted=(tmp_path,)),
            emit=events.append,
        )
        assert report.status == "failed" and not report.attempts
        batches = [e.data["targets"] for e in events if "targets" in e.data]
        assert len(batches) == bound
        assert len({member for batch in batches for member in batch}) == 3 * bound
        assert sum("returncode" in e.data for e in events) == 1


def test_coverage_rank_recovers_a_cold_named_wrapper(tmp_path):
    (tmp_path / "maths.py").write_text(
        "def rank_hits(a): return a\n\ndef compare(b): return b < 2\n"
    )
    index = RepoIndex.build(tmp_path, version="v3")
    ctx = select_context(
        index,
        "rank_hits",
        "RepoPilot-Full",
        "v3",
        spectrum={"maths.py": {1: (0, 3), 3: (2, 0)}},
        failed_count=2,
    )
    assert ctx.snippets[0].name == "compare"
    assert ctx.snippets[0].hits == ((3, 2, 0),)
