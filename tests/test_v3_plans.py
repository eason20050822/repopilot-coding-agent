"""Transfer checks use small, independently executable programs with fresh names."""

from __future__ import annotations

import ast
import textwrap

import pytest

from backend.engine.context import Context, Slice
from backend.engine.v3.evidence import ochiai
from backend.engine.v3.model import Change, Plan, Unit, rewrite
from backend.engine.v3.search import candidates


def proposals(source, issue=""):
    text = textwrap.dedent(source).strip() + "\n"
    ctx = Context((Slice("arbitrary.py", 1, "", text),), 0)
    return candidates(ctx, issue, "")


def run_rule(source, rule):
    options = proposals(source)
    chosen = next((r for r in options if r.plan.rule == rule), None)
    assert chosen, [p.plan.rule for p in options]
    updated = rewrite(chosen.unit.source, chosen.unit, chosen.plan)
    assert updated and updated != chosen.unit.source
    env = {}
    # Only these test-owned, synthetic snippets execute in this process.
    exec(compile(updated, "owned.py", "exec", dont_inherit=True), env)
    return env


def test_coverage_counts_tests_instead_of_loop_trips():
    assert ochiai(0, 0, 0) == ochiai(0, 5, 1) == 0
    assert ochiai(2, 0, 2) == 1
    assert ochiai(2, 4, 2) == pytest.approx(1 / 3**0.5)


def test_no_rewrites_inside_types():
    assert not proposals("def plain(a: bytes | str) -> dict[int, int] | None:\n    return a")


def test_utf8_splices_and_staleness():
    source = "    def 渲染(self, 行):\n        return 行 + '春天' + '！'  # 原注释\n"
    outside = "class A:\n" + source + "\n# no changes\n"
    u = Unit(Slice("text.py", 2, "A.渲染", source))
    tokens = [n for n in ast.walk(u.tree) if isinstance(n, ast.Constant)]
    edits = tuple(Change(n, repr(n.value * 2)) for n in tokens)
    plan = Plan("literal", "", 10, edits)
    assert rewrite(outside, u, plan) == outside.replace("春天", "春天春天").replace("！", "！！")
    assert rewrite(outside + " ", u, Plan("invalid", "", 10, edits * 2)) is None
    assert rewrite(outside.replace("春", "夏"), u, plan) is None


def test_single_evaluation_of_property_and_lazy_alternative():
    code = """
        def choose(getter, fallback):
            return getter() or fallback()
    """
    fn = run_rule(code, "coalesce-none")["choose"]
    for value in (0, "", False, [], 5):
        called = []
        assert fn(lambda v=value, log=called: log.append("get") or v, lambda: 99) is value
        assert called == ["get"]
    assert fn(lambda: None, lambda: 3) == 3


def test_avoid_mutating_existing_predicate():
    code = """
        def enabled(flags):
            if not flags:
                return True
            return all(flags)
    """
    assert "missing-only" not in {r.plan.rule for r in proposals(code, "empty and missing")}


def test_mutable_default_keeps_explicit_empty_container_and_docstring():
    fn = run_rule(
        '''
        def append_log(event, *, log=[]):
            """User description."""
            log.append(event)
            return log
    ''',
        "fresh-default",
    )["append_log"]
    assert fn.__doc__ == "User description."
    assert fn(1) == [1] and fn(2) == [2]
    given = []
    assert fn(3, log=given) is given and given == [3]


@pytest.mark.parametrize("expr", ["[{}] * n", "n * [{}]"])
def test_product_alias(expr):
    fn = run_rule(f"def lanes(n):\n    return {expr}", "independent-elements")["lanes"]
    result = fn(3)
    result[1]["x"] = 5
    assert result == [{}, {"x": 5}, {}]


def test_shared_mappings_and_iterator_lifetime():
    code = "def series(names):\n    return dict.fromkeys(names, [])"
    result = run_rule(code, "independent-elements")["series"](("p", "q"))
    result["p"].append(1)
    assert result["q"] == []
    code = "def limits(inputs):\n    return min(inputs), max(inputs)"
    assert run_rule(code, "reusable-iterable")["limits"](iter([4, 1, 8])) == (1, 8)
    assert not any(
        r.plan.rule == "reusable-iterable"
        for r in proposals("def gen(a):\n    for n in a:\n        yield n\n    yield from a")
    )


def test_escaped_buffer_can_be_replaced_from_its_own_iterator():
    code = """
        class State:
            def __init__(this):
                this.rows = {}
            def snapshot(this):
                return this.rows
            def load(this, rows):
                this.rows = dict(rows)
    """
    state = run_rule(code, "preserve-identity")["State"]()
    state.rows["a"] = 1
    original = state.snapshot()
    state.load((k, -v) for k, v in original.items())
    assert state.rows is original and original == {"a": -1}
    assert not any(
        r.plan.rule == "preserve-identity"
        for r in proposals(code.replace("return this.rows", "return dict(this.rows)"))
    )


def test_mutating_a_view_needs_a_snapshot():
    method = run_rule(
        """
        def trim(mapping):
            for key, amount in mapping.items():
                if not amount:
                    del mapping[key]
            return mapping
    """,
        "snapshot-iteration",
    )["trim"]
    assert method({"j": 0, "k": 1, "l": 0}) == {"k": 1}


def test_callback_key_reuse_does_not_run_a_replaced_callable():
    bus = run_rule(
        """
        class Stream:
            def notify(self):
                for fn in list(self.entries.values()):
                    fn()
    """,
        "live-snapshot",
    )["Stream"]()
    results = []
    bus.entries = {
        1: lambda: bus.entries.update({2: lambda: results.append(1)}),
        2: lambda: results.append(2),
        3: lambda: results.append(3),
    }
    bus.notify()
    assert results == [3]


def test_guarded_updates_require_both_effects():
    src = """
        class Pairs:
            def put(self, ref, value):
                self.primary[ref] = value
                self.aux.attach(ref, value)
            def discard(self, rid):
                item = self.primary.pop(rid)
                self.aux.unlink(rid, item)
    """
    assert "reuse-inverse" in {r.plan.rule for r in proposals(src)}
    assert "reuse-inverse" not in {
        r.plan.rule for r in proposals(src.replace("self.aux.unlink", "self.audit.unlink"))
    }
