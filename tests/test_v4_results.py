"""Cross-check published v4 evidence. No inference server, external repository or secrets."""

import ast
import json
import re
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from backend.benchmark import v4_results as reports
from backend.benchmark import v4_verify as verify
from backend.benchmark.freeze import HERE
from backend.benchmark.v4_lock import OUTPUT
from backend.config import PROJECT
from backend.harness_v4.edits import sha
from backend.harness_v4.protocol import ENGINE
from scripts.replay_v4 import same_test, verified


@pytest.fixture(scope="module")
def archive():
    return json.loads(OUTPUT.read_bytes())


def test_freeze_precedes_all_requests_and_batches_are_sequential(archive):
    # Git's committer date records the original +08:00 offset.
    assert reports.PROTOCOL_AT == datetime.fromisoformat("2026-12-29T18:20:35+08:00")
    first = reports.first_request(archive)
    assert datetime.fromisoformat(first) > reports.PROTOCOL_AT
    turns = [r["turns"] for r in archive["cohorts"]["projects"]["runs"].values()]
    wave = sorted((row[0] for row in turns), key=lambda t: t["started_at"])
    assert first == wave[0]["started_at"]

    def invalid_time(turn, field, value):
        with pytest.MonkeyPatch.context() as edits:
            edits.setitem(turn, field, value)
            with pytest.raises(ValueError):
                reports.first_request(archive)

    invalid_time(wave[0], "started_at", (reports.PROTOCOL_AT - timedelta(seconds=1)).isoformat())
    invalid_time(wave[1], "started_at", first)
    invalid_time(wave[0], "finished_at", turns[0][1]["finished_at"])
    invalid_time(wave[-1], "finished_at", wave[-1]["started_at"])


def test_optional_reexecution_binds_reviewed_bytes_and_checks_full_test_identity():
    with pytest.raises(ValueError, match="reviewed bytes"):
        verified(b"{}", "f" * 64)
    row = {"passed": ["x"], "failed": ["y"], "skipped": [], "returncode": 1, "timed_out": False}
    assert same_test(row, {**row, "duration_ms": 123})
    assert same_test(None, None)
    assert not same_test(row, None)
    assert not same_test(row, {**row, "failed": ["z"]})
    assert not same_test(row, {**row, "skipped": ["z"]})


def test_repair_modules_have_no_benchmark_or_answer_dependencies():
    corpus = json.loads((PROJECT / "frontend/public/data/v3/cases.json").read_bytes())
    filenames = {
        p.name
        for base in ("repos", "blind_repos")
        for p in (HERE / base).glob("*/*.py")
        if not p.name.startswith("test_")
    }
    paths = {
        Path(f"backend/benchmark/{key}") for key in ("blind_locations", "acceptance", "blind_repos")
    }
    forbidden = {row[name] for row in corpus for name in ("id", "title", "issue")} | filenames
    forbidden |= {path.name for path in paths} | {"case_id", "v4_notes.json", "v4_inputs.json"}
    for file in (PROJECT / "backend/harness_v4").glob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                assert "benchmark" not in (node.module or "")
            if isinstance(node, ast.Import):
                assert not any("benchmark" in mod.name for mod in node.names)
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert node.value not in forbidden
            if isinstance(node, ast.Attribute):
                assert node.attr != "case_id"
    for file in ENGINE.glob("*.mjs"):
        source = file.read_text(encoding="utf-8")
        assert not re.search(r"\b(?:fetch|benchmark|child_process|case_id|acceptance)\b", source)
        assert all(f"'{k}'" not in source and f'"{k}"' not in source for k in forbidden)
    assert "node:fs" not in (ENGINE / "protocol.mjs").read_text(encoding="utf-8")


def test_all_local_evidence_is_matched_and_does_not_include_private_settings(archive):
    view = reports.supplement()
    assert view["protocol_commit"] == reports.PROTOCOL_COMMIT
    original = json.loads((PROJECT / "frontend/public/data/v3/diagnostics.json").read_bytes())
    assert original["harness"] == view
    assert view["weights_sha256"] == original["model"]["weights_sha256"]
    assert view["quix_commit"] == original["transfer"]["commit"]
    assert archive["quixbugs_license"].strip()
    for group, total in (("projects", 30), ("quixbugs", 22)):
        metrics = view[group]["metrics"]
        assert metrics["total"] == total
        assert 0 <= metrics["accepted"] <= metrics["solved"] <= metrics["tested"] <= total
        assert total <= metrics["proposed"] <= 3 * total
        assert (
            metrics["compiled"]
            <= metrics["applied"]
            <= metrics["ready"]
            <= metrics["decoded"]
            <= metrics["proposed"]
        )
        assert metrics["pytest"] == metrics["compiled"] + total
        assert metrics["proposed"] - metrics["applied"] == sum(
            reports.blocked(view[group]).values()
        )
        for key, record in archive["cohorts"][group]["runs"].items():
            summary = view[group]["runs"][key]
            assert len(record["turns"]) == 3 or record["turns"][-1]["passed"]
            for step, turn in zip(summary["attempts"], record["turns"], strict=True):
                request = turn["request"]
                assert set(request) == {
                    "model",
                    "temperature",
                    "messages",
                    "response_format",
                    "max_tokens",
                }
                assert len(request["messages"]) == 2
                assert turn["response"]["choices"][0]["message"]["content"] == turn["reply"]
                for token in (
                    "Authorization: Bearer ",
                    "test_extra_acceptance",
                    "test_transfer_properties",
                    "blind_locations/",
                    "correct_python_programs/",
                    "v4_notes.json",
                ):
                    assert token not in str(request)
                if step["hash"]:
                    assert sha(turn["proposal"]["diff"]) == step["hash"]
                if turn["applied"]:
                    assert turn["review"] == "approved" and step["hash"]
                assert "usage" in step
            assert (
                summary["accepted"] is not None
                if summary["passed"]
                else summary["accepted"] is None
            )
    contents = OUTPUT.read_text(encoding="utf-8")
    assert not re.search(
        r"(?i)(?:[a-z]:[\\/]+(?:users|windows|program files)[\\/]+|/home/[^/]+/|bearer [0-9a-f]{64})",
        contents,
    )


@pytest.mark.parametrize(
    "kind",
    [
        "retry",
        "receipt",
        "input",
        "digest",
        "label",
        "skip",
        "feedback",
        "model",
        "time",
        "acceptance",
    ],
)
def test_audit_rejects_edited_evidence(archive, kind):
    data = deepcopy(archive)
    projects = data["cohorts"]["projects"]["runs"]
    first = next(iter(projects.values()))
    answer = first["turns"][0]
    steps = [s for r in projects.values() for s in r["turns"] if s["compiled"]]
    if kind == "retry":
        first["turns"].append(deepcopy(answer))
    elif kind == "receipt":
        answer["response"]["usage"]["total_tokens"] += 1
    elif kind == "input":
        answer["request"]["messages"][-1]["content"] += " changed"
    elif kind == "digest":
        steps[0]["proposal"]["sha256"] = "f" * 64
    elif kind == "label":
        steps[0]["passed"] = not steps[0]["passed"]
    elif kind == "skip":
        first["baseline"]["skipped"].append("fake::case")
    elif kind == "feedback":
        answer["proposal"]["cleaning"].append("invented")
    elif kind == "model":
        data["identity"]["weights_sha256"] = "0" * 64
    elif kind == "time":
        answer["inference_ms"] = 0
    else:
        first["extra"] = None if first["extra"] is not None else {}
    with pytest.raises(ValueError):
        verify.audit(data)


def test_partial_progress_requires_a_complete_observation():
    base = {
        "passed": ["a"],
        "failed": ["b", "c"],
        "skipped": [],
        "timed_out": False,
        "returncode": 1,
    }
    progress = {**base, "passed": ["a", "b"], "failed": ["c"]}
    regression = {**base, "passed": ["b"], "failed": ["a", "c"]}
    result = reports.effects(
        {
            "improved": [base, regression, progress],
            "trade": [base, regression],
            "lost": [base, {**progress, "timed_out": True}],
            "missing": [base, {**progress, "failed": []}],
            "never": [base, None],
        }
    )
    assert result == {
        "improved": ["improved", "trade"],
        "preserved": ["improved"],
        "trade_only": ["trade"],
    }
