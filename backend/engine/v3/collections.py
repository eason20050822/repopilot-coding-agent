"""Collection lifetime, reentrancy and mutation during iteration."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from .model import Change, Plan, Scope, one, same, simple

_MUTATIONS = {"add", "remove", "pop", "discard", "append", "insert", "extend", "clear", "update"}


def _delivery(s: Scope, loop: ast.For, snapshot: ast.Call) -> Iterator[Plan]:
    """A frozen values() view loses the key needed to check liveness."""
    if not (
        isinstance(loop.target, ast.Name)
        and len(snapshot.args) == 1
        and isinstance(snapshot.args[0], ast.Call)
        and isinstance(snapshot.args[0].func, ast.Attribute)
        and snapshot.args[0].func.attr == "values"
        and not snapshot.args[0].args
    ):
        return
    collection = snapshot.args[0].func.value
    if not simple(collection) or loop.orelse:
        return
    key = s.unit.fresh("key")
    value = loop.target.id
    source = ast.unparse(collection)
    # Check the exact key plus the original object, including repeated registrations.
    guard = f"if {key} not in {source} or {source}[{key}] is not {value}:\n    continue"
    yield Plan(
        "live-snapshot",
        "先固定键和值的对应关系，调用前检查这条注册是否仍然有效。",
        30,
        (
            Change(snapshot.args[0].func, f"{source}.items"),
            Change(loop.target, f"{key}, {value}"),
            Change(loop.body[0], guard, True),
        ),
    )


def iteration(s: Scope) -> Iterator[Plan]:
    for loop in s.loops:
        target = {n.id for n in ast.walk(loop.target) if isinstance(n, ast.Name)}
        calls = [n for stmt in loop.body for n in ast.walk(stmt) if isinstance(n, ast.Call)]
        callback = any(isinstance(c.func, ast.Name) and c.func.id in target for c in calls)
        source = loop.iter
        frozen = s.defined.get(source.id, source) if isinstance(source, ast.Name) else source
        if isinstance(frozen, ast.Call) and ast.unparse(frozen.func) in {"tuple", "list", "sorted"}:
            if callback:
                yield from _delivery(s, loop, frozen)
            continue
        owner = source
        if isinstance(source, ast.Call):
            if not isinstance(source.func, ast.Attribute) or source.func.attr not in {
                "items",
                "keys",
                "values",
                "get",
                "setdefault",
            }:
                continue
            owner = source.func.value
        if not isinstance(owner, (ast.Name, ast.Attribute, ast.Subscript)):
            continue
        writes = any(
            isinstance(c.func, ast.Attribute)
            and c.func.attr in _MUTATIONS
            and same(c.func.value, owner)
            for c in calls
        ) or any(
            isinstance(n, ast.Subscript)
            and isinstance(n.ctx, (ast.Del, ast.Store))
            and same(n.value, owner)
            for stmt in loop.body
            for n in ast.walk(stmt)
        )
        if (callback or writes) and "tuple" not in s.names:
            yield one(
                "snapshot-iteration",
                "遍历过程中集合可能被更改，按开始时的次序遍历快照。",
                29 if writes else 25,
                source,
                f"tuple({ast.unparse(source)})",
            )


def _replace(s: Scope, stmt: ast.stmt, left: ast.Attribute, value: ast.expr) -> Iterator[Plan]:
    if not isinstance(left.value, ast.Name) or left.value.id != s.receiver:
        return
    attr = left.attr
    if same(left, value) or ("exposed", attr) not in s.facts:
        return
    types = [fact[2] for fact in s.facts if fact[:2] == ("container", attr)]
    if len(types) != 1 or types[0] not in {"dict", "defaultdict", "list", "set"}:
        return
    target, new = ast.unparse(left), ast.unparse(value)
    if types[0] == "list":
        text = f"{target}[:] = {new}"
    else:
        # Evaluate the RHS before clearing: it may be a view over the same object.
        temp = s.unit.fresh("replacement")
        factory = "dict" if types[0] == "defaultdict" else types[0]
        text = f"{temp} = {factory}({new})\n{target}.clear()\n{target}.update({temp})"
    yield one(
        "preserve-identity", "容器已通过其他方法暴露，先计算新值，再原地替换内容。", 31, stmt, text
    )


def _inverse(s: Scope, stmt: ast.stmt, target: ast.Subscript) -> Iterator[Plan]:
    if not (
        isinstance(target.value, ast.Attribute)
        and simple(target.value)
        and isinstance(target.slice, ast.Name)
        and ast.unparse(target.value.value) == s.receiver
    ):
        return
    field = target.value.attr
    key = target.slice.id
    for kind, *args in s.facts:
        if kind != "inverse" or args[0] != field or args[2] == s.fn.name:
            continue
        related = f"{s.receiver}.{args[1]}"
        inverse = f"{s.receiver}.{args[2]}"
        if any(ast.unparse(c.func) == inverse for c in s.calls):
            continue
        if not any(
            c.lineno > stmt.lineno
            and isinstance(c.func, ast.Attribute)
            and ast.unparse(c.func.value) == related
            and any(same(arg, target.slice) for arg in c.args)
            for c in s.calls
        ):
            continue
        guard = f"if {key} in {ast.unparse(target.value)}:\n    {inverse}({key})"
        yield Plan(
            "reuse-inverse",
            "同一键会写入两个容器，覆盖前复用已存在的联动删除操作。",
            32,
            (Change(stmt, guard, True),),
        )


def class_state(s: Scope) -> Iterator[Plan]:
    if s.fn.name == "__init__" or not s.receiver:
        return
    for stmt, left, right in s.bindings:
        if isinstance(left, ast.Attribute):
            yield from _replace(s, stmt, left, right)
        if isinstance(left, ast.Subscript):
            yield from _inverse(s, stmt, left)
    fields = s.unit.snippet.fields
    for stmt in s.fn.body:
        if not (fields and isinstance(stmt, ast.Return) and isinstance(stmt.value, ast.Tuple)):
            continue
        items = stmt.value.elts
        names = {
            v.attr
            for v in items
            if isinstance(v, ast.Attribute) and ast.unparse(v.value) == s.receiver
        }
        missing = [name for name in fields if name not in names]
        if len(names) >= 2 and len(names) == len(items) and len(missing) == 1:
            components = [*(ast.unparse(v) for v in items), f"{s.receiver}.{missing[0]}"]
            yield one(
                "complete-projection",
                "键投影只遗漏了一个已声明字段，尝试区分该维度。",
                19,
                stmt.value,
                "(" + ", ".join(components) + ")",
            )
