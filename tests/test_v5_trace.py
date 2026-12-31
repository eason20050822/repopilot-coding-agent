"""Read-only observations under the real isolated pytest worker."""

from __future__ import annotations

import json

import pytest

from backend.harness_v4.execution import check, production_files
from backend.harness_v5 import card, delta
from backend.harness_v5.sandbox import collect, probe
from backend.harness_v5.trace import MAX_EVENTS, MAX_VALUE, preview
from backend.sandbox import Workspace

PROGRAM = """\
def limited(value, upper):
    distance = upper - value
    if distance > 0:
        return value
    return upper - 1

def untouched(data):
    return data
"""
CASES = """\
from maths import limited, untouched
def test_miss():
    invisible_to_agent = "do not collect test locals"
    assert limited(6,5) == 5
def test_within():
    assert limited(2,5) == 2
def test_below():
    assert limited(-1,4) == -1
def test_other():
    assert untouched(1234) == 1234
"""


def project(root, program=PROGRAM, tests=CASES):
    (root / "maths.py").write_text(program, encoding="utf8")
    (root / "test_math.py").write_text(tests, encoding="utf8")
    return Workspace(root)


@pytest.fixture(scope="module")
def observed(tmp_path_factory):
    with project(tmp_path_factory.mktemp("math")) as w:
        files = production_files(w.root)
        base = check(w.run_pytest())
        data = collect(w, files, base)
        return files, base, data, delta.select(files, base, data)


def test_same_function_same_frame_inputs_and_fork(observed):
    files, base, obs, d = observed
    assert obs["valid"] and obs["suite"]["passed"] == base["passed"]
    assert d["symbol"] == "maths.py::limited" and d["status"] == "paired"
    assert d["failed_hits"] == 1 and d["passed_hits"] == 2
    assert d["failure"]["args"] == {"value": "6", "upper": "5"}
    assert d["failure"]["path"] == [2, 3, 5]
    assert d["failure"]["return"] == "4"
    assert d["first_divergence_line"] == 3
    assert len(d["controls"]) == 2
    pair = d["controls"][0]
    assert pair["path"] == [2, 3, 4] and pair["return"] == "2"
    assert pair["delta"]["variables"]["distance"] == ["-1", "3"]
    assert pair["delta"]["pass_next"] == 4 and pair["delta"]["fail_next"] == 5
    assert "do not collect test locals" not in json.dumps(obs["records"])
    assert all(
        "test_" not in symbol for rec in obs["records"].values() for symbol in rec["functions"]
    )
    assert all(s.split("::")[0] in files for cov in delta.coverage(obs).values() for s in cov)


def test_honest_value_only_contrast_and_strict_prefix(observed):
    fail = observed[3]["failure"]
    same = {**fail, "args": {"value": "3", "upper": "5"}, "return": "3"}
    c = delta.contrast(fail, same)
    assert c["status"] == "same_path" and c["first_divergence_line"] is None
    assert c["variables"]["value"] == ["6", "3"]
    c = delta.contrast(fail, {**fail, "path": [2, 3]})
    assert c["status"] == "prefix" and c["first_divergence_line"] is None
    assert delta.contrast(fail, {**fail, "truncated": True})["status"] == "partial"


def test_no_pair_and_failed_control_are_not_made_up(observed):
    files, base, obs, d = observed
    single = delta.select(files, {**base, "passed": ["test_math.py::test_other"]}, obs)
    assert single["status"] == "fail_only" and not single["controls"]
    assert "No passing test" in card.build(single)["text"]
    for data, status in [
        ({**obs, "valid": False}, "drift"),
        ({**obs, "records": {k: {"functions": {}} for k in obs["records"]}}, "unobserved"),
    ]:
        unavailable = delta.select(files, base, data)
        assert unavailable["status"] == status
        assert "No reliable" in card.build(unavailable)["text"]


def test_card_budget_uses_tokenizer_not_character_heuristic(observed):
    focus = observed[-1]
    assert len(card.build(focus)["text"].encode()) <= card.LIMIT
    text = card.render(focus, 0)
    assert "distance=-1" in text and "distance=3" in text and "PASS 2" in text
    assert focus["failure"]["test"] not in text and "limited.if" in text
    sizes = iter([313, 251, 250])
    packed = card.build(focus, lambda _: [1] * next(sizes))
    assert packed["sizes"] == [313, 251, 250] and len(packed["ids"]) == 250
    card.verify(focus, packed)
    for change in ({"ids": []}, {"text": "new"}, {"sizes": [313, 249, 250]}, {"measure": "bytes"}):
        with pytest.raises(ValueError):
            card.verify(focus, {**packed, **change})
    with pytest.raises(ValueError):
        card.build(focus, lambda _: [1] * 251)
    with pytest.raises(ValueError):
        card.build(focus, lambda _: ["a"])


def test_event_cap_is_per_test_and_does_not_kill_the_test(tmp_path):
    test = """\
from maths import add
def test_many():
    assert add(9000)==9000
def test_small():
    assert add(0)==3
"""
    with project(
        tmp_path, "def add(n):\n    k=0\n    for i in range(n):\n        k+=1\n    return k\n", test
    ) as w:
        base = check(w.run_pytest())
        result = collect(w, production_files(w.root), base, budget=12)
    assert result["valid"]
    large, small = (
        result["records"]["test_math.py::test_" + suffix] for suffix in ("many", "small")
    )
    assert large["limited"] and large["events"] == 12
    assert small["events"] < 12 and not small["limited"]
    assert large["functions"]["maths.py::add"]["calls"][0]["exit"] == "incomplete"
    assert small["functions"]["maths.py::add"]["calls"][0]["return"] == "0"


def test_sensitive_alias_and_network_or_process_are_not_available(tmp_path, monkeypatch):
    monkeypatch.setenv("REPOPILOT_TEST_SECRET", "private-credential")
    outside = tmp_path.parent / (tmp_path.name + "-external")
    code = """\
def redaction(password, count):
    alias = password
    return {"payload": [alias]}

def bad():
    return 1
"""
    tests = f"""\
from maths import redaction, bad
import sys, socket, os, subprocess
from pathlib import Path
import pytest
def test_protected():
    assert 'REPOPILOT_TEST_SECRET' not in os.environ
    with pytest.raises(PermissionError): Path({str(outside)!r}).write_text('no')
    with pytest.raises(PermissionError): subprocess.run([sys.executable,'-V'])
    with socket.socket() as s:
        with pytest.raises(PermissionError): s.bind(('127.0.0.1',0))
    assert redaction('sensitive-alias',1)=={{"payload": ['sensitive-alias']}}
def test_failing():
    assert bad()==2
"""
    with project(tmp_path, code, tests) as w:
        baseline = check(w.run_pytest())
        assert len(baseline["passed"]) == 1 and not outside.exists()
        obs = collect(w, production_files(w.root), baseline)
        result = probe(w, baseline, {"old": baseline["passed"], "broken": baseline["failed"]})
        assert obs["valid"] and result["valid"]
        assert "sensitive-alias" not in json.dumps(obs["records"])
        assert "redacted" in json.dumps(obs["records"])
        assert not outside.exists() and not (w.root / ".pytest-scratch").exists()


def test_never_invoke_application_repr_or_properties():
    class DeliberatelyUnsafe:
        def __repr__(self):
            raise AssertionError("repr")

        @property
        def __dict__(self):
            raise AssertionError("descriptor")

    class Other(str):
        def __str__(self):
            raise AssertionError("str subclass")

    class Sequence(list):
        def __iter__(self):
            raise AssertionError("list subclass")

    assert preview(DeliberatelyUnsafe()) == "<DeliberatelyUnsafe>"
    assert "Other" in preview(Other("untrusted"))
    assert "Sequence" in preview(Sequence([1, 2]))
    assert preview(True) == "True" and preview(-7) == "-7"
    assert preview(1 << 2000) == "<large int>"
    assert preview("ab", "access_token") == "<redacted>"
    assert preview({"password": "private"}) == "{'password': <redacted>}"
    data = "do-not-display"
    assert data not in preview({"key": [data], "secret": data})
    assert preview(r"C:\Temp\app.py") == "<redacted>"
    assert preview("/home/name/app.py") == "<redacted>"
    assert len(preview(list(range(100000)))) <= MAX_VALUE
    cycle = []
    cycle.append(cycle)
    assert "…" in preview(cycle)


def test_compact_state_of_simple_objects_and_redacted_secrets():
    class Box:
        def __init__(self):
            self.count = 4
            self.secret = "not for display"

    class Point:
        __slots__ = ("x", "y")

    point = Point()
    point.x = 1
    assert preview(Box()) == "Box(count=4, secret=<redacted>)"
    assert preview(point) == "Point(x=1)"


@pytest.mark.parametrize("limit", [-1, 0, MAX_EVENTS + 1, True, float("inf")])
def test_invalid_budget_and_mismatched_production_snapshot(tmp_path, limit):
    with project(tmp_path) as w:
        with pytest.raises(ValueError, match="budget"):
            collect(w, production_files(w.root), {}, budget=limit)
        with pytest.raises(ValueError, match="snapshot"):
            collect(w, {"test_math.py": CASES}, {})
        with pytest.raises(ValueError, match="deadline"):
            collect(w, production_files(w.root), {}, timeout=limit)
