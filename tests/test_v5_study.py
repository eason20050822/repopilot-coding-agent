"""Isolation, pre-commitment, accounting and interruption policy without a GPU."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from backend.benchmark import v5_design as design
from backend.benchmark import v5_lock
from backend.benchmark import v5_study as study
from backend.harness_v4.edits import sha
from backend.harness_v5 import card


def test_no_dataset_reader_or_benchmark_in_harness():
    root = Path(__file__).resolve().parents[1] / "backend" / "harness_v5"
    for path in root.glob("*.py"):
        source = path.read_text(encoding="utf8")
        for text in (
            "blind_repos",
            "blind_locations",
            "quixbugs",
            "case_id",
            "test_041",
            "benchmark.",
            "v3_acceptance",
        ):
            assert text not in source
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ImportFrom):
                assert "benchmark" not in (node.module or "")
    assert v5_lock.TAG == "v5-trace-delta-freeze"


def row(arms):
    return {
        "issue": "Round nonnegative sizes up.",
        "files": {"measure.py": "def size(x):\n    return int(x)\n"},
        "baseline": {
            "failed": ["test_mod.py::test_size"],
            "passed": [],
            "skipped": [],
            "timed_out": False,
            "diagnostic": "FAILED test_size - mismatch",
        },
        "focus": {"status": "unobserved", "first_divergence_line": None},
        "observation": {"paths": "NEVER_SERIALIZE"},
        "arms": {
            a: {"turns": [], "shadow": "NEVER_SERIALIZE", "extra": "NEVER_SERIALIZE"} for a in arms
        },
    }


def test_cross_arm_local_data_and_supplemental_answers_never_forwarded():
    item = row(design.ARMS["quixbugs"])
    item["card"] = card.build(item["focus"], lambda s: [1, 2, 3])
    name = "DO_NOT_FORWARD"
    queue = [(name, arm) for arm in item["arms"]]
    batch = design.prompts({name: item}, queue)
    assert "NEVER_SERIALIZE" not in json.dumps(batch)
    for arm in item["arms"]:
        text = json.dumps(batch[design.key(name, arm)])
        assert name not in text
        assert ("Trace Delta & Invariant Card" in text) == (arm == "trace")
        assert ("No reliable trace" in text) == (arm == "trace")
    item["arms"]["trace"]["turns"] = [{"unsafe": "NEVER_SERIALIZE"}]
    item["focus"] = None
    item["card"] = None
    assert design.prompts({name: item}, queue[:2]) == {
        design.key(*pair): batch[design.key(*pair)] for pair in queue[:2]
    }


def test_rotation_exhaustion_and_early_stop():
    arms = design.ARMS["quixbugs"]
    names = ["alpha", "beta", "gamma"]
    rows = {k: row(arms) for k in names}
    order = design.active("quixbugs", rows, 1)
    assert order[::3] == list(zip(names, arms, strict=True))
    with pytest.raises(ValueError, match="previous"):
        design.active("quixbugs", rows, 2)
    for k, arm in order:
        rows[k]["arms"][arm]["turns"] = [{"passed": k == "alpha" and arm == "v4"}]
    second = design.active("quixbugs", rows, 2)
    assert len(second) == 8 and ("alpha", "v4") not in second
    assert second[0] == ("alpha", "ast")
    assert design.done([{"passed": False}] * 3)
    with pytest.raises(ValueError):
        design.done([{"passed": True}, {"passed": False}])
    with pytest.raises(ValueError):
        design.done([{"passed": False}] * 4)
    with pytest.raises(ValueError):
        list(design.slots("projects", names, 4))


def test_charged_before_request_no_second_draw_even_if_interrupted(tmp_path, monkeypatch):
    calls = []
    path = tmp_path / "job.json"

    def fail(client, body):
        assert path.with_suffix(".reserved").is_file()
        calls.append(body)
        raise TimeoutError("simulated")

    monkeypatch.setattr(study, "completion", fail)
    with pytest.raises(TimeoutError):
        study._draw(None, path, {}, "session")
    with pytest.raises(FileExistsError):
        study._draw(None, path, {}, "other")
    assert calls == [{}] and not path.exists()


def test_cannot_resume_ambiguous_slot_or_change_input(tmp_path, monkeypatch):
    path = tmp_path / "n--v4.json"
    fake = {"request": {}, "response": {"choices": [{"message": {"content": "{}"}}]}}
    monkeypatch.setattr(study, "completion", lambda client, request: fake)
    study._draw(None, path, {}, "session")
    assert study._receipt(tmp_path, "n--v4", {})["request"] == {}
    with pytest.raises(ValueError):
        study._receipt(tmp_path, "n--v4", {"different": True})
    # A completed response cannot be recovered from just the charge record.
    path.unlink()
    with pytest.raises(RuntimeError, match="redraw"):
        study.infer(tmp_path, {}, [("n", "v4")], tmp_path)


def test_exact_safety_decision_and_tampered_patch(tmp_path):
    digest = sha("approved bytes")
    proposal = {"diff": "approved bytes", "sha256": digest}
    path = tmp_path / f"n.{digest}.patch"
    path.write_text(proposal["diff"])
    assert study.decision_for(tmp_path, "n", proposal, {digest: "approved"}) == "approved"
    assert study.decision_for(tmp_path, "n", proposal, {digest: "denied"}) == "denied"
    assert study.decision_for(tmp_path, "n", {"sha256": ""}, {}) == "blocked"
    with pytest.raises(ValueError):
        study.decision_for(tmp_path, "n", proposal, {})
    path.write_text("different bytes")
    with pytest.raises(ValueError):
        study.decision_for(tmp_path, "n", proposal, {digest: "approved"})
    exact = sha("line\n")
    (tmp_path / f"n.{exact}.patch").write_bytes(b"line\r\n")
    with pytest.raises(ValueError):
        study.decision_for(tmp_path, "n", {"diff": "line\n", "sha256": exact}, {exact: "approved"})


def test_shadow_then_extra_gate_requires_every_group_and_arm():
    cohorts = {group: {"runs": {"demo": row(arms)}} for group, arms in design.ARMS.items()}
    with pytest.raises(ValueError):
        study.require_complete({"projects": cohorts["projects"]}, shadow=False)
    with pytest.raises(ValueError, match="Finish"):
        study.require_complete(cohorts, shadow=False)
    for cohort in cohorts.values():
        for variant in cohort["runs"]["demo"]["arms"].values():
            variant.update(turns=[{"passed": False, "compiled": False}] * 3, shadow=None)
    study.require_complete(cohorts, shadow=False)
    with pytest.raises(ValueError, match="incomplete"):
        study.require_complete(cohorts, shadow=True)
    for cohort in cohorts.values():
        for variant in cohort["runs"]["demo"]["arms"].values():
            variant["shadow"] = [None] * 3
    study.require_complete(cohorts, shadow=True)
    cohorts["projects"]["runs"]["demo"]["arms"]["trace"]["turns"][2]["compiled"] = True
    with pytest.raises(ValueError, match="shadow"):
        study.require_complete(cohorts, shadow=True)


def test_registration_is_create_only(tmp_path, monkeypatch):
    monkeypatch.setattr(v5_lock, "current", lambda: {"protocol": "example"})
    path = tmp_path / "seal.json"
    v5_lock.register(path)
    with pytest.raises(FileExistsError):
        v5_lock.register(path)
    monkeypatch.setattr(v5_lock, "LOCK", path)
    path.write_text('{"protocol":"altered"}')
    with pytest.raises(ValueError, match="seal"):
        v5_lock.identity()
