"""Cross-check published traces, reports, AST graphs and patches without rerunning the suite."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

from backend.benchmark.catalog import catalog
from backend.benchmark.metrics import summarize
from backend.benchmark.report import render
from backend.benchmark.run_swe_eval import fingerprint
from backend.config import PROJECT
from backend.graph.types import STRATEGIES, Event, Report
from backend.sandbox import Workspace
from backend.sandbox.patch import apply_diff

PUBLIC = PROJECT / "frontend" / "public" / "data"
RESULTS = PROJECT / "backend" / "benchmark" / "results.json"
MARKDOWN = PROJECT / "docs" / "SWE_BENCH_REPORT.md"


def test_repository_links_resolve_in_source_and_rendered_notes():
    for doc in [
        PROJECT / "README.md",
        RESULTS.with_name("case_notes.md"),
        *MARKDOWN.parent.glob("*.md"),
    ]:
        text = doc.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)\n]+)\)", text):
            link = urlsplit(target)
            if link.scheme or link.netloc or not link.path:
                continue
            path = (doc.parent / unquote(link.path)).resolve()
            assert path.is_relative_to(PROJECT) and path.exists(), (doc.name, target)


@pytest.fixture(scope="module")
def evidence() -> dict:
    return json.loads(RESULTS.read_bytes())


def test_published_data_matches_current_fixtures(evidence):
    cases = catalog()
    categories = Counter(case.category for case, _ in cases.values())
    assert set(categories) == {"boundary", "state", "async", "parsing", "regression"}
    assert len(cases) >= 25 and min(categories.values()) >= 5
    assert evidence["cases"] == [case.model_dump() for case, _ in cases.values()]
    assert evidence["source_sha256"] == fingerprint()
    assert {"v1"} <= evidence["versions"].keys() <= {"v1", "v2"}
    assert {p.stem for p in (PUBLIC / "runs").glob("*.json")} == cases.keys()
    assert json.loads((PUBLIC / "cases.json").read_bytes()) == evidence["cases"]
    assert json.loads((PUBLIC / "results.json").read_bytes()) == evidence


def test_documentation_tables_and_metrics_can_be_regenerated(evidence):
    for experiment in evidence["versions"].values():
        assert experiment["metrics"] == summarize(experiment["runs"])
    assert MARKDOWN.read_text(encoding="utf-8").strip() == render(evidence).strip()


def _check_outcomes(report: Report) -> None:
    assert report.runner == "langgraph" and report.engine == "local"
    assert report.status in {"passed", "failed"}
    assert report.baseline_passed and report.baseline_failed
    assert set(report.baseline_passed).isdisjoint(report.baseline_failed)
    assert report.full_tokens > 0 and report.context_tokens > 0
    assert len(report.attempts) <= (3 if report.strategy == STRATEGIES[-1] else 1)
    winner = report.status == "passed"
    for i, attempt in enumerate(report.attempts, 1):
        assert i == attempt.number and attempt.diff
        assert attempt.passed == (winner and i == len(report.attempts))
        assert attempt.rolled_back == (attempt.applied and not attempt.passed)
        assert set(attempt.regressions) <= set(report.baseline_passed)
        if attempt.passed:
            assert attempt.syntax_ok and attempt.applied
            assert not attempt.regressions and not attempt.failures
    if winner:
        assert report.diff and report.diff == report.attempts[-1].diff
    else:
        assert not report.diff


def test_experiments_use_same_inputs_and_no_hidden_retries(evidence):
    baseline = {}
    for version, experiment in evidence["versions"].items():
        assert experiment["runs"].keys() == {case["id"] for case in evidence["cases"]}
        for case_id, records in experiment["runs"].items():
            assert records.keys() == set(STRATEGIES)
            for strategy, raw in records.items():
                report = Report.model_validate(raw)
                assert (report.strategy, report.version) == (strategy, version)
                _check_outcomes(report)
                control = (
                    sorted(report.baseline_passed),
                    sorted(report.baseline_failed),
                    report.full_tokens,
                )
                assert baseline.setdefault(case_id, control) == control, (
                    case_id,
                    strategy,
                    version,
                )


def test_patches_marked_valid_apply_and_compile_on_pristine_sources(evidence):
    """Skip duplicate edits across experiments. Roll back before testing the next candidate."""
    for case_id, (_, root) in catalog().items():
        patches = {
            attempt["diff"]
            for experiment in evidence["versions"].values()
            for report in experiment["runs"][case_id].values()
            for attempt in report["attempts"]
            if attempt["syntax_ok"]
        }
        with Workspace(root) as ws:
            for diff in sorted(patches):
                receipt = apply_diff(ws.root, diff)
                for path in receipt.paths:
                    compile(ws.resolve(path).read_bytes(), path, "exec", dont_inherit=True)
                receipt.rollback()
                for path in receipt.paths:
                    assert ws.resolve(path).read_bytes() == (root / path).read_bytes()


def _check_graph(graph: dict, root: Path) -> None:
    files = {p.relative_to(root).as_posix() for p in root.rglob("*.py")}
    symbols = {s["id"] for s in graph["symbols"]}
    assert set(graph["files"]) == files
    assert len(symbols) == len(graph["symbols"]) > 0
    for symbol in graph["symbols"]:
        assert symbol["path"] in files
        assert 1 <= symbol["start"] <= symbol["end"]
    for kind, nodes in (("calls", symbols), ("imports", files)):
        for edge in graph[kind]:
            assert {edge["source"], edge["target"]} <= nodes
            assert edge["line"] >= 1


def _check_replay(events: list[Event], report: Report) -> None:
    assert events[0].node == "INDEX_REPO" and events[-1].node == "FINAL_REPORT"
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert [e.elapsed_ms for e in events] == sorted(e.elapsed_ms for e in events)
    assert any(e.kind == "line" and e.node == "REPRODUCE_BUG" for e in events)
    tests = {e.attempt: e.data for e in events if "returncode" in e.data}
    assert tests[0]["failed"] == report.baseline_failed
    assert tests[0]["passed"] == report.baseline_passed
    assert not any(t["timed_out"] for t in tests.values())
    diffs = [e.data["diff"] for e in events if e.node == "GENERATE_DIFF" and e.data.get("diff")]
    assert diffs == [a.diff for a in report.attempts]
    for a in report.attempts:
        if a.syntax_ok:
            assert tests[a.number]["failed"] == a.failures
            remaining = set(tests[a.number]["passed"])
            assert set(a.regressions) == set(report.baseline_passed) - remaining
            if a.passed:
                assert tests[a.number]["returncode"] == 0
                assert set(report.baseline_failed) <= remaining
        if a.reflection:
            assert any(
                e.node == "SELF_HEAL_REFLECT"
                and e.attempt == a.number
                and e.message == a.reflection
                for e in events
            )


@pytest.mark.parametrize(("folder", "version"), [("runs-v1", "v1"), ("runs", "v2")])
def test_all_replays_match_full_strategy_and_have_resolved_graphs(evidence, folder, version):
    latest = evidence["versions"][version]
    for case_id, (case, root) in catalog().items():
        replay = json.loads((PUBLIC / folder / f"{case_id}.json").read_bytes())
        assert replay["case"] == case.model_dump()
        events = [Event.model_validate(event) for event in replay["events"]]
        expected = latest["runs"][case_id][STRATEGIES[-1]]
        assert [e.data["report"] for e in events if e.kind == "result"] == [expected]
        _check_replay(events, Report.model_validate(expected))
        graphs = [e.data["graph"] for e in events if "graph" in e.data]
        assert len(graphs) == 1
        _check_graph(graphs[0], root)


def test_public_tool_examples_match_schemas_and_audit():
    data = json.loads((PUBLIC / "tools.json").read_bytes())
    tools = {t["name"]: t for t in data["tools"]}
    assert len(tools) == 6 and tools.keys() == data["examples"].keys()
    assert {e["tool"] for e in data["audit"] if e["status"] == "ok"} == tools.keys()
    assert any(e["status"] == "blocked" for e in data["audit"])
    for name, example in data["examples"].items():
        call = example["request"]
        assert call["jsonrpc"] == "2.0" and call["method"] == "tools/call"
        assert call["params"]["name"] == name
        args = call["params"]["arguments"]
        schema = tools[name]["inputSchema"]
        assert set(schema.get("required", ())) <= args.keys() <= schema["properties"].keys()
        required = set(tools[name]["outputSchema"].get("required", ()))
        assert required <= example["result"].keys()


def test_no_machine_paths_addresses_or_credentials_in_published_traces():
    # Check serialized files. A literal backslash appears twice in JSON.
    private = re.compile(
        r"(?i)\b[a-z]:(?:\\\\|/)|/(?:users|home|tmp|private/var|usr|opt)/|"
        r"\b0x[0-9a-f]{7,}\b|\b(?:gh[pousr]_|github_pat_|sk-)[a-z0-9_-]{20,}"
    )
    for path in (RESULTS, *PUBLIC.rglob("*.json")):
        if private.search(path.read_text(encoding="utf-8")):
            pytest.fail(f"Review potentially sensitive content in {path.name}")
