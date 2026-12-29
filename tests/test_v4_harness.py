"""No model, benchmark solutions, network, or private data are needed for these tests."""

import json
from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from backend.benchmark.v4_history import analyze
from backend.benchmark.v4_verify import _check_receipt
from backend.harness_v4.edits import inventory, render, translate
from backend.harness_v4.execution import check, production_files, run_proposal, verdict
from backend.harness_v4.feedback import compress, retry
from backend.harness_v4.protocol import compose, evidence
from backend.sandbox import Workspace
from backend.sandbox.patch import apply_diff

CODE = {
    "a.py": "def charge(n):\n    return n * 2\n",
    "b.py": "def valid(n):\n    if n == 0:\n        return True\n    return n > 0\n",
}


def edit(start, end, *lines):
    return {"start": start, "end": end, "new_lines": list(lines)}


def message(*edits):
    return json.dumps({"change": "respect the integer contract", "edits": edits})


def test_historical_three_causes_measured_from_answers():
    data = analyze()
    assert data["labels"] == {"converted": 26, "unchanged": 3, "syntax": 6, "invalid": 55}
    assert data["top_three"] == {
        "nested_definition": 55,
        "unclosed_string": 6,
        "unchanged_ast": 3,
    }
    assert data["feedback"] == {
        "retries": 60,
        "assert_text": 7,
        "placeholder": 40,
        "over_900_chars": 2,
    }
    assert data["compiled"] == 26 and data["regression_proposals"] == 15


def test_edit_uses_two_disjoint_original_ranges_and_rolls_back_bytes(tmp_path):
    for filename, body in CODE.items():
        (tmp_path / filename).write_bytes(body.replace("\n", "\r\n").encode())
    raw = message(edit(4, 5, "if n == 0:", "    return False"), edit(2, 2, "return n * 3"))
    proposal = translate(raw, CODE)
    assert proposal["reason"] == ""
    assert proposal["edits"][1]["old_lines"] == ["    if n == 0:", "        return True"]
    receipt = apply_diff(tmp_path, proposal["diff"])
    assert (tmp_path / "a.py").read_text().endswith("    return n * 3\n")
    assert (tmp_path / "b.py").read_text().endswith("        return False\n    return n > 0\n")
    receipt.rollback()
    for path, text in CODE.items():
        assert (tmp_path / path).read_bytes() == text.replace("\n", "\r\n").encode()


def test_order_and_number_of_inserted_lines_do_not_shift_second_edit():
    raw = message(edit(4, 4, "m = n", "if m == 0:"), edit(6, 6, "return m > 1"))
    result = translate(raw, CODE)
    assert result["sha256"]
    assert render(CODE, result["edits"])["b.py"].endswith("return m > 1\n")


def test_deterministic_cleaning_never_needs_an_extra_answer():
    raw = message(edit(2, 2, "```python", "def charge(n):", "    return n + 1", "```"))
    result = translate("```json\n" + raw + "\n```", CODE)
    assert result["diff"] and result["cleaning"] == [
        "outer_fence",
        "code_fence",
        "matching_def",
        "reindent",
    ]
    assert result["edits"][0]["new_lines"] == ["    return n + 1"]
    assert translate(message(edit(2, 2, "2|    return n + 1")), CODE)["diff"] == result["diff"]
    changed = translate(message(edit(4, 5, "if n < 1:", "return False")), CODE)
    assert "indent_one_child" in changed["cleaning"]
    assert changed["edits"][0]["new_lines"][1] == "        return False"


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("{}", "shape"),
        ("null", "shape"),
        (message(), "shape"),
        ('{"change":"a","change":"b","edits":[]}', "shape"),
        (message(edit(True, 2, "return 42")), "shape"),
        (message(edit(1, 1, "return 42")), "range"),
        (message(edit(2, 4, "return 42")), "range"),
        (message(edit(2, 2, "return n"), edit(2, 2, "return n - 1")), "overlap"),
        (message(edit(2, 2, "return n*2  # unchanged")), "unchanged"),
        (message(edit(2, 2, "def other(n):", "    return n")), "wrapper"),
        (message(edit(2, 2, "def charge(m):", "    return m")), "wrapper"),
        (message(edit(2, 2, "def charge(n) -> str:", "    return n")), "wrapper"),
        (message(edit(2, 2, "async def charge(n):", "    return n")), "wrapper"),
        (message(edit(2, 2, "return n"), edit(6, 6, "import os")), "import"),
        (message(edit(2, 2, "return n"), edit(6, 6, "not valid code")), "syntax"),
        (message(edit(2, 2, "return no_such_name")), "undefined"),
        (message(edit(2, 2, "if n ? 1")), "syntax"),
        (message(edit(2, 2, "import unknown_package", "return n")), "import"),
        (message(edit(2, 2, "from math import not_here", "return n")), "import"),
        (message(edit(2, 2, "return globals()")), "policy"),
        (message(edit(2, 2, "return open('note')")), "policy"),
        (message(edit(2, 2, *["n += 1"] * 25)), "size"),
        (message(edit(2, 2, "return n"), edit(4, 5), edit(6, 6)), "shape"),
    ],
)
def test_preflight_fails_closed(raw, reason):
    result = translate(raw, CODE)
    assert result["reason"] == reason
    assert not result["diff"] and not result["sha256"]


@pytest.mark.parametrize("path", ["test_x.py", "tests/y.py", "../x.py", "/prod.py", "C:/src/x.py"])
def test_restricted_inventory(path):
    with pytest.raises(ValueError):
        inventory({path: CODE["a.py"]})


def test_feedback_preserves_assertion_values_and_new_regression():
    test = {
        "failed": ["checks.py::test_delta", "checks.py::test_beta"],
        "timed_out": False,
        "diagnostic": (
            "____ test_delta ____\n    assert charge(2) == 6\n"
            "E   assert 4 == 6\nE    +  where 4 = charge(2)\n"
            + "irrelevant text\n" * 200
            + "____ test_beta ____\n    assert usable(7)\nE   assert False\n"
        ),
    }
    text = compress(test, ["checks.py::test_beta"])
    assert text.startswith("test_beta")
    assert all(s in text for s in ("assert charge(2)", "assert 4 == 6", "where 4 = charge(2)"))
    assert "irrelevant" not in text and len(text) < 1200
    turn = {
        "applied": True,
        "compiled": True,
        "test": test,
        "regressions": ["checks.py::test_beta"],
        "fixed": [],
        "duplicate": False,
        "proposal": translate(message(edit(2, 2, "return n")), CODE),
    }
    prompt = retry(turn)
    assert "Reverted" in prompt and "lost: test_beta" in prompt and "2..2" in prompt
    error = retry({**turn, "test": None, "compiled": False, "error": "decode failed"})
    assert "Reverted before pytest: decode failed" in error


def test_feedback_does_not_destroy_whitespace_or_include_successful_cases():
    test = {
        "failed": ["p.py::test_parts"],
        "timed_out": False,
        "diagnostic": "____ test_parts ____\n>       assert split('a  b')\nE   assert 'a b' == 'a  b'",
    }
    assert "assert split('a  b')" in compress(test)
    assert "assert 'a b' == 'a  b'" in compress(test)


def test_rejected_preflight_costs_one_turn_and_never_runs_pytest(tmp_path, monkeypatch):
    (tmp_path / "a.py").write_text(CODE["a.py"], encoding="utf8")
    with Workspace(tmp_path) as ws:
        files = production_files(ws.root)
        monkeypatch.setattr(Workspace, "run_pytest", lambda *a, **kw: pytest.fail("unexpected"))
        answer = message(edit(2, 2, "return unknown"))
        proposal = translate(answer, files)
        outcome = run_proposal(ws, {"files": files}, proposal, "blocked", [])
        assert outcome["test"] is None and not outcome["applied"]
        turn = {**outcome, "proposal": proposal, "reply": answer}
        assert "undefined" in retry(turn)
        with pytest.raises(ValueError, match="override"):
            run_proposal(ws, {"files": files}, proposal, "approved", [])
        assert production_files(ws.root) == files


def test_success_requires_all_existing_tests_and_no_new_skip():
    base = {"passed": ["a"], "failed": ["b"], "skipped": ["c"]}
    good = {**base, "passed": ["b", "a"], "failed": [], "timed_out": False, "returncode": 0}
    assert verdict(base, good)["passed"]
    for change in (
        {"skipped": []},
        {"skipped": ["b", "c"]},
        {"passed": ["b"]},
        {"timed_out": True},
        {"returncode": 2},
    ):
        assert not verdict(base, {**good, **change})["passed"]


def test_schema_and_prompt_contain_only_supplied_production_and_diagnostics():
    base = {
        "diagnostic": "E   assert 7 == 8",
        "failed": ["tests/x.py::test_delta"],
        "timed_out": False,
    }
    (payload,) = compose([evidence("example requirement", CODE, base, [])])
    text = payload["messages"][1]["content"]
    assert "2|    return n * 2" in text and "4|    if n == 0" in text
    assert "assert 7 == 8" in text and "tests/x.py" not in text
    schema = payload["response_format"]["json_schema"]["schema"]
    validator = Draft202012Validator(schema)
    assert validator.is_valid(json.loads(message(edit(2, 2, "return n"))))
    assert not validator.is_valid(json.loads(message(edit(1, 2, "return n"))))


def test_replay_keeps_receipts_unique_and_metered():
    turn = {
        "reply": "{}",
        "started_at": "2026-12-01T01:00:00+00:00",
        "finished_at": "2026-12-01T01:00:01+00:00",
        "inference_ms": 100,
        "response": {
            "id": "a",
            "model": "qwen2.5-coder-7b-instruct-q4_k_m",
            "choices": [
                {"message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop"}
            ],
            "usage": {"prompt_tokens": 99, "completion_tokens": 1, "total_tokens": 100},
        },
    }
    seen = set()
    _check_receipt(turn, seen)
    with pytest.raises(ValueError):
        _check_receipt(turn, seen)
    invalid = deepcopy(turn)
    invalid["response"]["usage"]["total_tokens"] = 0
    with pytest.raises(ValueError):
        _check_receipt(invalid, set())


def test_real_pytest_and_rollback_and_no_hidden_inputs(tmp_path):
    (tmp_path / "a.py").write_text(CODE["a.py"], encoding="utf8")
    (tmp_path / "test_a.py").write_text(
        "from a import charge\n"
        "def test_delta(): assert charge(2) == 6\n"
        "def test_zero(): assert charge(0) == 0\n",
        encoding="utf8",
    )
    with Workspace(tmp_path) as ws:
        files = production_files(ws.root)
        assert list(files) == ["a.py"]
        base = check(ws.run_pytest(timeout=30))
        row = {"baseline": base, "files": files}
        wrong = translate(message(edit(2, 2, "return n + 4")), files)
        result = run_proposal(ws, row, wrong, "approved", [])
        assert result["rolled_back"] and result["regressions"] == ["test_a.py::test_zero"]
        assert result["fixed"] == ["test_a.py::test_delta"]
        assert not result["passed"] and production_files(ws.root) == files
        right = translate(message(edit(2, 2, "return n * 3")), files)
        with pytest.raises(ValueError):
            run_proposal(ws, row, right, "pending", [])
        success = run_proposal(ws, row, right, "approved", [])
        assert success["passed"] and not success["rolled_back"]
        changed = {**success["test"], "skipped": ["test_a.py::test_delta"]}
        assert not verdict(base, changed)["passed"]
    assert (tmp_path / "a.py").read_text(encoding="utf8") == CODE["a.py"]
