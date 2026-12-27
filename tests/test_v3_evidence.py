"""Rebuild v3 evidence from public, event-level decisions without re-running repairs."""

from __future__ import annotations

import ast
import json
from copy import deepcopy

import pytest

from backend.benchmark.freeze import HERE, SEAL, verify_suite
from backend.benchmark.generalization import SPLITS, VERSIONS, audit, split_metrics
from backend.benchmark.localization import score
from backend.benchmark.metrics import summarize
from backend.benchmark.recording import validate_pytest
from backend.benchmark.run_swe_eval import check, fingerprint
from backend.benchmark.v3_analysis import (
    FULL,
    STORE,
    WEB,
    accepted,
    assemble,
    family_summary,
    paired,
    wilson,
)
from backend.benchmark.v3_report import artifacts
from backend.config import PROJECT
from backend.graph.types import Event, Report


@pytest.fixture(scope="module")
def experiment():
    return json.loads((STORE / "v3.json").read_bytes())


def test_registration_covers_every_input_and_original_outcome(experiment):
    seal = json.loads(SEAL.read_bytes())
    assert all(experiment[k] == v for k, v in verify_suite().items())
    assert experiment["source_sha256"] == fingerprint(extended=True)
    assert seal["registered_at"] < experiment["generated_at"]
    assert list(seal["baseline"]) == SPLITS["blind"]
    assert (HERE / "v3_freeze.json").is_file()
    assert all(
        set(row["failed_before"]) <= set(row["extra"]) and row["failed_before"]
        for row in seal["baseline"].values()
    )
    assert set(json.loads((PROJECT / "frontend/src/blindZh.json").read_bytes())) == set(
        SPLITS["blind"]
    )
    assert experiment["splits"] == SPLITS
    assert sum(SPLITS.values(), []) == [c["id"] for c in experiment["cases"]]
    assert experiment["cases"] == json.loads((WEB / "cases.json").read_bytes())
    assert experiment["split_metrics"] == split_metrics(experiment)
    assert tuple(experiment["versions"]) == VERSIONS
    for v in VERSIONS:
        runs = experiment["versions"][v]["runs"]
        assert summarize(runs) == experiment["versions"][v]["metrics"]
        assert set(runs) == {c["id"] for c in experiment["cases"]}
        for i, baseline in seal["baseline"].items():
            for report in runs[i].values():
                for key in ("baseline_failed", "baseline_passed"):
                    assert sorted(report[key]) == baseline[key]


def test_public_replays_are_exact_and_have_no_unlogged_validation(experiment):
    traces = {}
    for v in VERSIONS:
        directory = WEB / f"runs-{v}"
        by_case = experiment["versions"][v]["runs"]
        assert {f.stem for f in directory.glob("*.json")} == by_case.keys()
        for case in experiment["cases"]:
            i = case["id"]
            payload = json.loads((directory / f"{i}.json").read_bytes())
            assert payload["case"] == case
            events = payload["events"]
            traces.setdefault(i, {})[v] = events
            report = Report.model_validate(by_case[i][FULL])
            validate_pytest(report, [Event.model_validate(e) for e in events])
            assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
            diffs = [e["data"]["diff"] for e in events if e["data"].get("diff")]
            assert diffs == [a.diff for a in report.attempts]
            plans = [e["data"]["candidates"] for e in events if e["data"].get("candidates")]
            if v != "v3":
                assert not plans
                continue
            for candidates, a in zip(plans, report.attempts, strict=True):
                assert 1 <= len(candidates) <= 3
                assert candidates[0]["target"] == a.target
                assert candidates[0]["rule"] == a.rule
                assert [c["score"] for c in candidates] == sorted(
                    (c["score"] for c in candidates), reverse=True
                )
                for c in candidates:
                    assert c["line"] >= 1 and c["sites"] >= 1
                    assert 0 <= c["failed_hits"] <= len(report.baseline_failed)
                    assert 0 <= c["passed_hits"] <= len(report.baseline_passed)
    assert audit(experiment, traces) == experiment["audit"]
    assert score(experiment, traces) == json.loads((WEB / "localization.json").read_bytes())


def test_recording_distinguishes_mutant_timeout_from_broken_baseline(experiment):
    runs = experiment["versions"]["v3"]["runs"]
    case = next(
        i
        for i, row in runs.items()
        if any(a["detail"] == "pytest timeout" for a in row[FULL]["attempts"])
    )
    report = Report.model_validate(runs[case][FULL])
    events = [
        Event.model_validate(e)
        for e in json.loads((WEB / f"runs-v3/{case}.json").read_bytes())["events"]
    ]
    validate_pytest(report, events)
    hanging = next(e for e in events if e.data.get("timed_out"))
    assert hanging.node == "APPLY_AND_VERIFY"
    assert report.attempts[hanging.attempt - 1].rolled_back
    early = deepcopy(events)
    early[hanging.seq - 1].data["duration_ms"] = 1
    with pytest.raises(RuntimeError, match="timed-out"):
        validate_pytest(report, early)
    baseline = next(e for e in events if e.node == "REPRODUCE_BUG" and "returncode" in e.data)
    baseline.data["timed_out"] = True
    with pytest.raises(RuntimeError, match="Original pytest"):
        validate_pytest(report, events)


def test_development_and_blind_text_never_enter_candidate_modules():
    roots = (PROJECT / "backend/engine", PROJECT / "backend/indexer")
    corpus = json.loads((WEB / "cases.json").read_bytes())
    filenames = {
        p.name
        for folder in ("repos", "blind_repos")
        for p in (HERE / folder).glob("*/*.py")
        if not p.name.startswith("test_")
    }
    forbidden = {c[key] for c in corpus for key in ("id", "issue", "title")}
    forbidden |= {
        "case_id",
        "blind_locations",
        "blind_repos",
        "blind_manifest.json",
        "issue_variants.json",
        "acceptance",
        "diagnostics.json",
    }
    for root in roots:
        for path in root.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    assert "benchmark" not in (node.module or "")
                if isinstance(node, ast.Import):
                    assert all("benchmark" not in n.name for n in node.names)
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    assert node.value not in forbidden, (path.name, node.value)
                    assert node.value not in filenames, (path.name, node.value)
                if isinstance(node, ast.Attribute):
                    assert node.attr != "case_id", path


def test_acceptance_and_public_assets_are_bound_to_patch_identity(experiment):
    study = json.loads((STORE / "acceptance.json").read_bytes())["experiment"]
    assert accepted(experiment, study) == assemble()[2]["accepted"]
    missing = deepcopy(study)
    missing["details"].pop()
    with pytest.raises(RuntimeError, match="Not all"):
        accepted(experiment, missing)
    bad = deepcopy(study)
    bad["details"][0]["diff_sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="mismatched"):
        accepted(experiment, bad)
    for path, text in artifacts().items():
        assert path.read_text(encoding="utf-8") == text


def test_wilson_and_paired_counts_come_from_projects(experiment):
    assert wilson(0, 30) == [0, 11.35]
    assert wilson(30, 30) == [88.65, 100]
    with pytest.raises(ValueError):
        wilson(0, 0)
    ids = SPLITS["blind"]
    rows = paired(experiment, ids)
    assert sorted(sum((rows[k] for k in ("gained", "lost", "both", "neither")), [])) == ids
    n = experiment["split_metrics"]["blind"]
    assert (
        len(rows["gained"]) - len(rows["lost"]) == n["v3"][FULL]["solved"] - n["v2"][FULL]["solved"]
    )
    groups, rates = family_summary(experiment)
    assert len(groups) == 21 and set(rates) == set(VERSIONS)


def test_python_314_preserves_every_v3_decision(experiment):
    special = json.loads((STORE / "3.14" / "v3.json").read_bytes())
    only_v3 = {**special, "versions": {"v3": special["versions"]["v3"]}}
    check(only_v3, experiment, versions=["v3"])
    assert special["audit"]["v3"] == experiment["audit"]["v3"]
    assert special["split_metrics"] == split_metrics(special)
    assert (
        json.loads((STORE / "3.14/localization.json").read_bytes())["versions"]["v3"]
        == json.loads((WEB / "localization.json").read_bytes())["versions"]["v3"]
    )
