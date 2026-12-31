"""Synthetic faults only. Check probe order, independent measurement, and feedback."""

from __future__ import annotations

import inspect
import json
from copy import deepcopy

import pytest

from backend.harness_v4.execution import check, production_files
from backend.harness_v5 import delta, protocol
from backend.harness_v5.edits import translate
from backend.harness_v5.execution import evaluate, shadow
from backend.harness_v5.ranking import decision, rank, schedule
from backend.harness_v5.sandbox import collect, same_cases
from backend.sandbox import Workspace

FILES = {"gauge.py": "def cap(x):\n    if x < 0:\n        return -x\n    return x\n"}
BASE = {
    "passed": ["t::test_a", "t::test_b", "t::test_c", "t::test_other"],
    "failed": ["t::test_cap", "t::test_d"],
    "diagnostic": "FAILED t::test_cap - assert 8 == 6",
    "timed_out": False,
}


def answer(*args):
    return json.dumps(
        {
            "change": "Bound the value.",
            "edits": [{"site": name, "code": source} for name, source in args],
        }
    )


def test_selects_controls_covering_both_changes():
    plan = schedule(
        BASE,
        {
            "t::test_c": {"a": [1, 2, 3]},
            "t::test_a": {"a": [1, 2]},
            "t::test_b": {"b": [4, 5]},
            "t::test_other": {"unrelated": [1, 2, 3]},
        },
        {
            "edits": [
                {"symbol": "a", "pieces": [{"line": 1, "end": 3}]},
                {"symbol": "b", "pieces": [{"line": 4, "end": 4}]},
            ]
        },
    )
    assert plan == {"old": ["t::test_c", "t::test_b"], "broken": BASE["failed"]}


def test_coverage_ties_cold_edit_and_no_controls():
    p = translate(answer(("cap.if", "x <= 0")), FILES)
    hits = {k: {"gauge.py::cap": [2, 4]} for k in reversed(BASE["passed"])}
    assert schedule(BASE, hits, p)["old"] == BASE["passed"][:2]
    assert schedule(BASE, {}, p)["old"] == BASE["passed"][:1]
    assert schedule({**BASE, "passed": []}, hits, p)["old"] == []
    with pytest.raises(ValueError):
        schedule(BASE, {}, {"edits": []})


def candidate(cost, loss=0, gain=1, valid=True):
    return {
        "proposal": {"cost": cost},
        "probe": {"fixed": ["a"] * gain, "lost": ["b"] * loss, "valid": valid},
        "test": None,
    }


def test_leader_prefers_invariants_then_fewer_failures_then_smaller_change():
    old = candidate(4, gain=2)
    assert decision([old]) == "full"
    assert decision([old, candidate(1, gain=1)]) == "outscored"
    assert decision([old, candidate(2, gain=2)]) == "full"
    assert decision([old, old]) == "outscored"
    assert decision([old, candidate(1, loss=1, gain=3)]) == "lost_control"
    assert decision([old, candidate(1, gain=0)]) == "no_improvement"
    assert decision([old, candidate(1, valid=False)]) == "inconclusive"
    assert decision([old, {**old, "probe": None}]) == "blocked"
    board = rank([old, candidate(3, gain=1), candidate(1, loss=1, gain=4)])
    assert [row["turn"] for row in board] == [1, 2, 3]
    assert board[2]["risk"] == 1


def test_full_measurement_can_demote_a_candidate():
    previously_first = {
        **candidate(1, gain=2),
        "test": {"timed_out": False, "returncode": 1},
        "fixed": ["a"],
        "regressions": ["b"],
    }
    turns = [previously_first, candidate(2, gain=1)]
    assert rank(turns)[0]["turn"] == 2 and decision(turns) == "full"
    previously_first["test"]["timed_out"] = True
    assert rank(turns)[1]["risk"] == 2


def test_arms_differ_only_by_card_and_request_has_no_benchmark_fields():
    assert tuple(inspect.signature(protocol.request).parameters) == (
        "issue",
        "files",
        "baseline",
        "history",
        "card",
    )
    marker = "PRIVATE_ORACLE_NEVER_FORWARD"
    base = {**BASE, "extra": marker, "oracle": marker}
    prompt = protocol.request("Clamp magnitudes.", FILES, base, [])
    full = protocol.request("Clamp magnitudes.", FILES, base, [], "CONTROL_MARKER")
    assert marker not in json.dumps(full)
    assert prompt["max_tokens"] == 2048 and prompt["temperature"] == 0
    assert "CONTROL_MARKER" not in json.dumps(prompt)
    assert "assert 8 == 6" in prompt["messages"][1]["content"]
    tail = full["messages"][1]
    tail["content"] = "\n\n".join(
        block for block in tail["content"].split("\n\n") if "CONTROL_MARKER" not in block
    )
    assert prompt == full
    schema = prompt["response_format"]["json_schema"]["schema"]["properties"]["edits"]
    assert schema["maxItems"] == 2 and schema["minItems"] == 1
    keys = schema["items"]["properties"]["site"]["enum"]
    assert keys == ["cap.if", "cap.return", "cap.return~2"]
    with pytest.raises(ValueError):
        protocol.schema(["site", "site"])


@pytest.mark.parametrize("history", [[{"passed": False}] * 3, [{"passed": True}]])
def test_cannot_query_after_budget_or_success(history):
    with pytest.raises(ValueError):
        protocol.request("Issue", FILES, BASE, history)


def project(path):
    (path / "gauge.py").write_text(FILES["gauge.py"], encoding="utf8")
    (path / "test_gauge.py").write_text(
        """\
from gauge import cap
def test_a(): assert cap(2)==2
def test_b(): assert cap(3)==3
def test_c(): assert cap(-2)==2
def test_d(): assert cap(-9)==6
def test_cap(): assert cap(8)==6
""",
        encoding="utf8",
    )


def test_real_probe_blocks_then_shadow_counts_then_atomic_edit_succeeds(tmp_path):
    project(tmp_path)
    with Workspace(tmp_path) as ws:
        base = check(ws.run_pytest())
        obs = collect(ws, FILES, base)
        hits = delta.coverage(obs)
        assert obs["valid"]
        history = []

        def attempt(*pairs):
            reply = answer(*pairs)
            proposal = translate(reply, FILES)
            assert not proposal["reason"]
            turn = evaluate(ws, FILES, base, hits, reply, proposal, "approved", history)
            assert turn["compiled"] and turn["rolled_back"]
            assert production_files(ws.root) == FILES
            history.append(turn)
            return turn

        first = attempt(("cap.return~2", "x+1"))
        assert first["decision"] == "lost_control"
        assert first["test"] is None and len(first["probe"]["order"]) == 1
        feedback = protocol.request("Bound magnitudes", FILES, base, history)
        assert "Broke previous PASS" in str(feedback) and "assert 3 == 2" in str(feedback)
        second = attempt(("cap.return~2", "min(x, 6)"))
        assert second["decision"] == "full" and not second["passed"]
        assert second["fixed"] == ["test_gauge.py::test_cap"]
        assert second["board"][0]["turn"] == 2
        assert "partial improvement from attempt 2" in str(
            protocol.request("Bound magnitudes", FILES, base, history)
        )
        third = attempt(("cap.return", "min(-x, 6)"), ("cap.return~2", "min(x, 6)"))
        assert third["passed"] and third["board"][0]["turn"] == 3
        before = deepcopy(history)
        audited = [shadow(ws, FILES, base, turn) for turn in history]
        assert len(audited[0]["regressions"]) == 2
        assert same_cases(audited[2]["test"], third["test"]) and audited[2]["passed"]
        assert history == before and production_files(ws.root) == FILES


def test_full_suite_detects_a_regression_outside_overlap_subset(tmp_path):
    project(tmp_path)
    with Workspace(tmp_path) as ws:
        base = check(ws.run_pytest())
        reply = answer(("cap.return", "6"), ("cap.return~2", "min(6, x)"))
        p = translate(reply, FILES)
        turn = evaluate(ws, FILES, base, {}, reply, p, "approved", [])
        assert turn["decision"] == "full" and not turn["probe"]["lost"]
        assert turn["regressions"] == ["test_gauge.py::test_c"] and not turn["passed"]
        assert turn["board"][0]["risk"] == 1


def test_denied_duplicate_tampered_and_blocked(tmp_path):
    project(tmp_path)
    with Workspace(tmp_path) as ws:
        bad = answer(("cap.if", "new_unknown"))
        proposal = translate(bad, FILES)
        assert proposal["reason"] == "undefined"
        with pytest.raises(ValueError, match="override"):
            evaluate(ws, FILES, BASE, {}, bad, proposal, "approved", [])
        record = evaluate(ws, FILES, BASE, {}, bad, proposal, "blocked", [])
        assert "new_unknown" in str(protocol.request("Clamp", FILES, BASE, [record]))
        reply = answer(("cap.if", "x <= 0"))
        proposal = translate(reply, FILES)
        denied = evaluate(ws, FILES, BASE, {}, reply, proposal, "denied", [record])
        dup = evaluate(ws, FILES, BASE, {}, reply, proposal, "denied", [record, denied])
        assert dup["duplicate"] and not dup["compiled"]
        with pytest.raises(ValueError, match="requires"):
            shadow(ws, FILES, BASE, denied)
        with pytest.raises(ValueError, match="reproduce"):
            evaluate(ws, FILES, BASE, {}, reply, {**proposal, "cost": 0}, "approved", [])
        ws.resolve("gauge.py").write_bytes(b"def cap():\n    return 3\n")
        with pytest.raises(RuntimeError, match="snapshot"):
            evaluate(ws, FILES, BASE, {}, reply, proposal, "approved", [])
