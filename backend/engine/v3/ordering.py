"""Recover ordering invariants from producers and downstream folds."""

from __future__ import annotations

import ast
import itertools
from collections.abc import Iterator

from .model import Change, Plan, Scope, one, same


def _ordering(call: ast.Call) -> tuple[ast.expr, ast.Lambda] | None:
    if isinstance(call.func, ast.Attribute) and call.func.attr == "sort":
        source = call.func.value
    elif ast.unparse(call.func) == "sorted" and len(call.args) == 1:
        source = call.args[0]
    else:
        return None
    if len(call.keywords) != 1:
        return None
    option = call.keywords[0]
    if (
        option.arg == "key"
        and isinstance(option.value, ast.Lambda)
        and len(option.value.args.args) == 1
    ):
        return source, option.value
    return None


def _opposite(left: ast.expr, right: ast.expr) -> bool:
    return any(
        isinstance(a, ast.UnaryOp) and isinstance(a.op, ast.USub) and same(a.operand, b)
        for a, b in ((left, right), (right, left))
    )


def _signed(s: Scope, source: ast.expr, key: ast.Lambda) -> Iterator[Plan]:
    value = key.body
    if not (
        isinstance(value, ast.Subscript)
        and isinstance(value.value, ast.Name)
        and value.value.id == key.args.args[0].arg
        and isinstance(value.slice, ast.Constant)
        and type(value.slice.value) is int
    ):
        return
    producers = [
        c.args[0]
        for c in s.calls
        if isinstance(c.func, ast.Attribute)
        and c.func.attr == "append"
        and same(c.func.value, source)
        and len(c.args) == 1
        and isinstance(c.args[0], ast.Tuple)
        and c.lineno < key.lineno
    ][:20]
    for left, right in itertools.combinations(producers, 2):
        if len(left.elts) != len(right.elts):
            continue
        for column, (a, b) in enumerate(zip(left.elts, right.elts, strict=True)):
            if column == value.slice.value or not _opposite(a, b):
                continue
            expr = f"({ast.unparse(value)}, {key.args.args[0].arg}[{column}])"
            yield one(
                "signed-ties",
                "生产者成对写入符号相反的变化量，同一主键先处理负变化。",
                29,
                value,
                expr,
            )


def _group(s: Scope, loop: ast.For, key: ast.Lambda) -> Iterator[Plan]:
    if not (isinstance(key.body, ast.Tuple) and isinstance(loop.target, ast.Name)):
        return
    parts = key.body.elts
    sort_fields = [
        part.attr
        for part in parts
        if isinstance(part, ast.Attribute)
        and isinstance(part.value, ast.Name)
        and part.value.id == key.args.args[0].arg
    ]
    if len(sort_fields) != len(parts):
        return
    for stmt, left, right in s.bindings:
        if not (
            isinstance(left, ast.Name)
            and isinstance(right, ast.Subscript)
            and ast.unparse(right.slice) == "-1"
            and loop in s.unit.ancestors(stmt)
            and isinstance(right.value, ast.Name)
        ):
            continue
        names = {left.id, loop.target.id}
        fields = set()
        for predicate in (v for v in ast.walk(loop) if isinstance(v, ast.Compare)):
            if len(predicate.ops) != 1 or not isinstance(predicate.ops[0], ast.Eq):
                continue
            a, b = predicate.left, predicate.comparators[0]
            if (
                isinstance(a, ast.Attribute)
                and isinstance(b, ast.Attribute)
                and a.attr == b.attr
                and {ast.unparse(a.value), ast.unparse(b.value)} == names
            ):
                fields.add(a.attr)
        if not fields or not fields.issubset(sort_fields):
            continue
        ordered = sorted(parts, key=lambda part: part.attr not in fields)
        if ordered == parts:
            continue
        if not any(
            isinstance(c.func, ast.Attribute)
            and c.func.attr == "append"
            and same(c.func.value, right.value)
            and loop in s.unit.ancestors(c)
            for c in s.calls
        ):
            continue
        for ret in s.fn.body:
            if (
                not isinstance(ret, ast.Return)
                or ret.value is None
                or not same(right.value, ret.value)
            ):
                continue
            reordered = "(" + ", ".join(map(ast.unparse, ordered)) + ")"
            restore = f"sorted({ast.unparse(ret.value)}, key={ast.unparse(key)})"
            yield Plan(
                "group-before-fold",
                "相邻比较依赖相同分组，先按相等字段聚合，再恢复输出顺序。",
                32,
                (Change(key.body, reordered), Change(ret.value, restore)),
            )


def ordering(s: Scope) -> Iterator[Plan]:
    for call in s.calls:
        if not (info := _ordering(call)):
            continue
        source, key = info
        yield from _signed(s, source, key)
        for loop in s.loops:
            if loop.iter is call:
                yield from _group(s, loop, key)
