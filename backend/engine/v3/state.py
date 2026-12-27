"""Project state consistently across initialization, transition and memoization."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from .model import Change, Plan, Scope, reads, same, simple


def _records(s: Scope) -> Iterator[tuple[ast.Tuple, ast.Tuple, ast.Tuple]]:
    """Bind the three versions of a queued record without relying on variable names."""
    for _, popped, getter in s.bindings:
        if not (
            isinstance(popped, ast.Tuple)
            and 2 <= len(popped.elts) <= 8
            and isinstance(getter, ast.Call)
        ):
            continue
        method = ast.unparse(getter.func).split(".")[-1]
        if method == "heappop" and len(getter.args) == 1:
            owner = getter.args[0]
        elif method in {"pop", "popleft"} and isinstance(getter.func, ast.Attribute):
            owner = getter.func.value
        else:
            continue
        if not isinstance(owner, ast.Name):
            continue
        initial = s.defined.get(owner.id)
        if (
            isinstance(initial, ast.Call)
            and initial.args
            and ast.unparse(initial.func).endswith("deque")
        ):
            initial = initial.args[0]
        if not isinstance(initial, (ast.List, ast.Tuple)) or len(initial.elts) != 1:
            continue
        seed = initial.elts[0]
        if not isinstance(seed, ast.Tuple) or len(seed.elts) != len(popped.elts):
            continue
        for call in s.calls:
            if call.lineno <= getter.lineno:
                continue
            if (
                ast.unparse(call.func).split(".")[-1] == "heappush"
                and len(call.args) == 2
                and same(call.args[0], owner)
            ):
                pushed = call.args[1]
            elif (
                isinstance(call.func, ast.Attribute)
                and call.func.attr in {"append", "appendleft"}
                and same(call.func.value, owner)
                and len(call.args) == 1
            ):
                pushed = call.args[0]
            else:
                continue
            if isinstance(pushed, ast.Tuple) and len(pushed.elts) == len(popped.elts):
                yield seed, popped, pushed


def _bounded(s: Scope, current: ast.expr, future: ast.expr) -> bool:
    if not (
        isinstance(current, ast.Name)
        and isinstance(future, ast.BinOp)
        and isinstance(future.op, (ast.Add, ast.Sub))
        and reads(future, current.id)
        and simple(future.left)
        and simple(future.right)
    ):
        return False
    for stmt in s.nodes:
        if isinstance(stmt, ast.If) and isinstance(stmt.test, ast.Compare):
            if (
                reads(stmt.test, current.id)
                and any(isinstance(op, (ast.Continue, ast.Break, ast.Return)) for op in stmt.body)
                and any(reads(stmt.test, name) for name in s.params)
            ):
                return True
    return False


def _keys(s: Scope, table: ast.Name) -> Iterator[ast.expr]:
    for node in s.nodes:
        if isinstance(node, ast.Subscript) and same(node.value, table):
            yield node.slice
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"get", "setdefault", "pop", "add", "discard"}
            and same(node.func.value, table)
            and node.args
        ):
            yield node.args[0]
        if (
            isinstance(node, ast.Compare)
            and len(node.ops) == 1
            and isinstance(node.ops[0], (ast.In, ast.NotIn))
            and same(node.comparators[0], table)
        ):
            yield node.left


def _expand(key: ast.expr, extra: ast.expr) -> Change:
    return Change(key, f"({ast.unparse(key)}, {ast.unparse(extra)})")


def state_keys(s: Scope) -> Iterator[Plan]:
    for seed, popped, pushed in _records(s):
        columns = list(zip(seed.elts, popped.elts, pushed.elts, strict=True))
        for initial, current, future in columns:
            if not _bounded(s, current, future) or not simple(initial):
                continue
            for _, table, records in s.bindings:
                if not isinstance(table, ast.Name) or not isinstance(records, (ast.Dict, ast.Set)):
                    continue
                keys = records.keys if isinstance(records, ast.Dict) else records.elts
                if len(keys) != 1 or keys[0] is None:
                    continue
                for start, old, new in columns:
                    if old is current or not same(start, keys[0]) or not simple(new):
                        continue
                    live = list(_keys(s, table))
                    # Never expose a new key shape through the public result or
                    # pass the table to a consumer whose key contract is unknown.
                    occurrences = sum(
                        isinstance(n, ast.Name) and n.id == table.id and isinstance(n.ctx, ast.Load)
                        for n in s.nodes
                    )
                    if len(live) != occurrences or not any(same(k, new) for k in live):
                        continue
                    discovered = any(
                        isinstance(s.unit.parents[k], ast.Compare) for k in live
                    ) and any(
                        isinstance(s.unit.parents[k], ast.Call)
                        and isinstance(s.unit.parents[k].func, ast.Attribute)
                        and s.unit.parents[k].func.attr == "add"
                        for k in live
                    )
                    if not discovered and not any(same(k, old) for k in live):
                        continue
                    if not all(same(k, old) or same(k, new) for k in live):
                        continue
                    changes = [_expand(keys[0], initial)]
                    changes.extend(_expand(k, current if same(k, old) else future) for k in live)
                    yield Plan(
                        "state-dimension",
                        "队列记录含影响后续可达性的受限维度，将其同步加入初始键、查询键和后继键。",
                        35,
                        tuple(changes),
                    )
