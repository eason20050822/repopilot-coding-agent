"""Exercise real subprocess boundaries, async calls and early stops."""

import json
import sys

import pytest

from backend.harness_v4.execution import check, production_files
from backend.harness_v5 import delta
from backend.harness_v5.sandbox import collect, probe
from backend.sandbox import Workspace


def write(path, code, tests):
    (path / "sample.py").write_text(code, encoding="utf8")
    (path / "test_sample.py").write_text(tests, encoding="utf8")


@pytest.mark.skipif(not hasattr(sys, "monitoring"), reason="Requires the upstream execution guard")
def test_trace_budget_never_disables_an_independent_monitoring_limit(tmp_path):
    from backend.benchmark.transfer import GUARD

    package = tmp_path / "python_programs"
    package.mkdir()
    (package / "sample.py").write_text(
        "def count(n):\n    while n > 0:\n        n -= 1\n    return n\n", encoding="utf8"
    )
    (tmp_path / "conftest.py").write_text("import pytest\n" + GUARD, encoding="utf8")
    (tmp_path / "test_monitoring.py").write_text(
        "from python_programs.sample import count\n"
        "def test_long(): assert count(1_500_000) == 0\n"
        "def test_short(): assert count(2) == 0\n",
        encoding="utf8",
    )
    with Workspace(tmp_path) as ws:
        base = check(ws.run_pytest())
        obs = collect(ws, production_files(ws.root), base)
        assert obs["valid"] and "production line limit" in obs["suite"]["diagnostic"]
        assert obs["records"][base["failed"][0]]["limited"]
        assert not obs["records"][base["passed"][0]]["limited"]
        plan = {"old": base["passed"], "broken": base["failed"]}
        result = probe(ws, base, plan)
        assert result["valid"] and not result["fixed"] and not result["lost"]
        assert "production line limit" in result["test"]["diagnostic"]


def test_resumption_recursion_yield_and_exception(tmp_path):
    write(
        tmp_path,
        """\
import asyncio
async def forward(x):
    await asyncio.sleep(0)
    return x + 1

def down(x):
    if not x:
        return 0
    return down(x - 1) + 1

def steps():
    yield 7
    yield from [3]

def broken():
    raise ValueError("failure")

def recover():
    try:
        broken()
    except ValueError:
        return None
""",
        """\
from sample import forward, down, steps, recover, broken
import asyncio

def test_ok():
    assert asyncio.run(forward(2)) == 3
    assert down(3) == 3
    assert list(steps())==[7,3]
    assert recover() is None

def test_fail():
    broken()
""",
    )
    with Workspace(tmp_path) as ws:
        base = check(ws.run_pytest())
        report = collect(ws, production_files(ws.root), base)
        assert base["passed"] == ["test_sample.py::test_ok"] and report["valid"]
        functions = report["records"][base["passed"][0]]["functions"]

        def samples(key):
            return functions["sample.py::" + key]["calls"]

        assert len(samples("forward")) == 1 and samples("forward")[0]["return"] == "3"
        assert not samples("forward")[0]["yields"]
        assert [s["return"] for s in samples("down")] == ["3", "2", "1", "0"]
        assert samples("steps")[0]["yields"] == ["7", "3"]
        assert samples("recover")[0]["return"] == "None"
        assert samples("broken")[0]["exit"] == "raised"


def test_step_probe_is_exact_ordered_and_stops_on_regression(tmp_path):
    write(
        tmp_path,
        "def tweak(x):\n    return x\n",
        """\
from sample import tweak
def test_broken(): assert tweak(4)==5
def test_keep(): assert tweak(1)==1
def test_keep_too(): assert tweak(2)==2
def test_unrelated(): assert True
""",
    )
    with Workspace(tmp_path) as w:
        base = check(w.run_pytest())
        plan = {"old": list(reversed(base["passed"][:2])), "broken": base["failed"]}
        p = probe(w, base, plan)
        assert p["valid"] and not p["fixed"] and p["order"] == plan["old"] + plan["broken"]
        w.resolve("sample.py").write_text("def tweak(x):\n    return x+1\n", encoding="utf8")
        p = probe(w, base, plan)
        assert p["valid"] and p["order"] == [plan["old"][0]]
        assert p["lost"] == p["order"] and not p["fixed"]
        assert "test_broken" not in p["test"]["diagnostic"]
        w.resolve("sample.py").write_text(
            "def tweak(x):\n    return max(x, x + (x>3))\n", encoding="utf8"
        )
        p = probe(w, base, plan)
        assert p["valid"] and p["fixed"] == base["failed"] and not p["lost"]
        assert p["test"]["returncode"] == 0
    assert (tmp_path / "sample.py").read_text(encoding="utf8") == "def tweak(x):\n    return x\n"


def test_no_reliable_evidence_on_drift_or_missing_tests(tmp_path):
    write(
        tmp_path, "def f():\n    return 1\n", "from sample import f\ndef test_f(): assert f()==2\n"
    )
    with Workspace(tmp_path) as w:
        base = check(w.run_pytest())
        files = production_files(w.root)
        fake = {**base, "failed": ["test_sample.py::test_absent"]}
        result = collect(w, files, fake)
        assert not result["valid"] and result["records"] == {}
        assert delta.coverage(result) == {}
        assert delta.select(files, fake, result)["status"] == "drift"
        result = probe(w, fake, {"old": [], "broken": fake["failed"]})
        assert not result["valid"]


def test_explicit_subset_does_not_accept_expressions_paths_or_unseen_tests(tmp_path):
    with Workspace(tmp_path) as w:
        base = {"passed": ["p::x"], "failed": ["p::y"]}
        for old, broken in [
            (["p::x", "p::x"], ["p::y"]),
            (["p::y"], ["p::y"]),
            (["p::x"], []),
            (["-k"], ["p::y"]),
            (["../p::x"], ["p::y"]),
            ([], ["p::z"]),
            ("p::x", ["p::y"]),
        ]:
            with pytest.raises(ValueError, match="probe|Probe"):
                probe(w, base, {"old": old, "broken": broken})


def test_worker_wall_timeout_discards_partial_trace(tmp_path):
    write(
        tmp_path,
        "def f():\n    while True:\n        pass\n",
        "from sample import f\ndef test_slow(): f()\n",
    )
    with Workspace(tmp_path) as ws:
        result = collect(ws, production_files(ws.root), {}, budget=5, timeout=0.7)
        assert not result["valid"] and result["suite"]["timed_out"] and not result["records"]
        assert result["suite"]["returncode"] == 124


def test_custom_collection_rules_exclude_test_code(tmp_path):
    (tmp_path / "pytest.ini").write_text("[pytest]\npython_files = spec*.py\n", encoding="utf8")
    (tmp_path / "spec_math.py").write_text(
        "from sample import f\ndef test_match(): assert f(1)==2\n", encoding="utf8"
    )
    (tmp_path / "sample.py").write_text("def f(y):\n    return y\n", encoding="utf8")
    with Workspace(tmp_path) as ws:
        files = production_files(ws.root)
        assert set(files) == {"sample.py"}
        base = check(ws.run_pytest())
        obs = collect(ws, files, base)
        assert obs["valid"]
        assert "spec_math.py::test_match" in obs["records"]
        assert "test_match" not in json.dumps(obs["records"][base["failed"][0]])
        with pytest.raises(ValueError):
            collect(ws, {**files, "spec_math.py": "not allowed"}, base)


def test_probe_preserves_collection_with_non_ascii_parameter_ids(tmp_path):
    write(
        tmp_path,
        "def f(x):\n    return x\n",
        """\
from sample import f
import pytest
@pytest.mark.parametrize("x",[1,2],ids=["a::edge", "case-[b]"])
def test_s(x): assert f(x)==1
""",
    )
    with Workspace(tmp_path) as ws:
        base = check(ws.run_pytest())
        p = probe(ws, base, {"old": base["passed"], "broken": base["failed"]})
        assert p["valid"] and len(p["order"]) == 2
        assert "a::edge" in p["order"][0]
