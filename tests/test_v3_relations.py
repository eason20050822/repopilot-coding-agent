"""Cross-method transfers and negative controls, without benchmark imports."""

import ast
import asyncio
import textwrap
from datetime import datetime, timedelta

import pytest

from backend.engine.context import Context, Slice
from backend.engine.v3.model import rewrite
from backend.engine.v3.search import candidates


def plans(source, issue=""):
    source = textwrap.dedent(source).strip() + "\n"
    return candidates(Context((Slice("sample.py", 1, "", source),), 0), issue, "")


def repair(source, rule, issue=""):
    items = plans(source, issue)
    for candidate in items:
        if candidate.plan.rule != rule:
            continue
        updated = rewrite(candidate.unit.source, candidate.unit, candidate.plan)
        assert updated
        ast.parse(updated)
        scope = {}
        exec(compile(updated, "example.py", "exec", dont_inherit=True), scope)
        return scope
    pytest.fail(f"{rule} not among {[p.plan.rule for p in items]}")


def test_key_convention_requires_a_single_unambiguous_pipeline():
    src = """
        class Group:
            def add(self, label, strength):
                self.data[label.strip().upper()] = strength
            def weight(self, key):
                return self.data.get(key)
    """
    group = repair(src, "key-agreement")["Group"]()
    group.data = {}
    group.add(" led ", 15)
    assert group.weight("led ") == 15
    conflict = (
        src
        + """
            def clear(self, key):
                return self.data.pop(key.strip().lower())
    """
    )
    assert not any(item.plan.rule == "key-agreement" for item in plans(conflict))


def test_projection_expands_reads_and_writes_consistently():
    src = """
        class Amount:
            def compute(self, units, per_unit):
                if units not in self.rows:
                    self.rows[units] = units * per_unit
                return self.rows[units]
    """
    obj = repair(src, "parameter-projection")["Amount"]()
    obj.rows = {}
    assert obj.compute(3, 2) == 6
    assert obj.compute(3, 4) == 12
    assert len(obj.rows) == 2
    assert not any(
        p.plan.rule == "parameter-projection"
        for p in plans(src.replace("units * per_unit", "units ** 2"))
    )


def test_eviction_of_derived_values_preserves_unrelated_entries():
    src = """
        class Shape:
            def resize(self, code, length):
                self.sides[code] = length
            def area(self, code):
                if code in self.squares:
                    return self.squares[code]
                self.squares[code] = self.sides[code] ** 2
                return self.squares[code]
    """
    obj = repair(src, "invalidate-projection")["Shape"]()
    obj.sides, obj.squares = {}, {"old": 3}
    obj.resize("tag", 2)
    assert obj.area("tag") == 4
    obj.resize("tag", 4)
    assert obj.squares == {"old": 3}
    assert obj.area("tag") == 16


@pytest.mark.parametrize("collection", ["tuple", "list"])
def test_stable_unique_does_not_require_reiteration(collection):
    source = f"def unique(xs):\n    return {collection}(set(xs))"
    method = repair(source, "ordered-unique")["unique"]
    assert list(method(iter([6, 7, 2, 6, 7]))) == [6, 7, 2]


def test_full_duration_and_first_match_only():
    fn = repair(
        """
        def seconds(a, b):
            dt = a - b
            return dt.seconds
    """,
        "duration-total",
    )["seconds"]
    now = datetime(2024, 2, 28)
    assert fn(now, now + timedelta(hours=49, microseconds=500000)) == -176400.5
    assert not any(
        p.plan.rule == "duration-total"
        for p in plans("def seconds(item):\n    return item.seconds")
    )


def test_non_finite_and_boolean_inputs_are_distinct():
    fn = repair(
        """
        def valid(value):
            return isinstance(value, (int, float))
    """,
        "finite-numbers",
        "reject invalid values",
    )["valid"]
    assert all(fn(value) for value in (0, -0.25, 10**700))
    assert not any(fn(value) for value in (True, False, float("nan"), float("-inf"), "45"))


def test_lazy_allocation_no_duplicate_side_effect():
    src = """
        import asyncio
        async def once(table, name, factory):
            task = table.setdefault(name, asyncio.create_task(factory()))
            return await task
    """
    fn = repair(src, "lazy-task")["once"]

    async def check():
        seen, table = [], {}

        async def work():
            seen.append(1)
            return len(seen)

        assert await asyncio.gather(fn(table, 1, work), fn(table, 1, work)) == [1, 1]
        assert seen == [1]

    asyncio.run(check())


def test_cancel_one_waiter_keeps_the_same_pending_task_alive():
    src = """
        import asyncio
        class Pool:
            async def wait(self, key, job):
                if key not in self.pending:
                    self.pending[key] = asyncio.create_task(job())
                return await self.pending[key]
    """
    pool = repair(src, "isolate-waiter")["Pool"]()
    pool.pending = {}

    async def check():
        gate = asyncio.Event()
        ready = asyncio.Event()

        async def worker():
            ready.set()
            await gate.wait()
            return "done"

        first = asyncio.create_task(pool.wait(1, worker))
        await ready.wait()
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert not pool.pending[1].cancelled()
        gate.set()
        assert await pool.wait(1, worker) == "done"

    asyncio.run(asyncio.wait_for(check(), 2))
