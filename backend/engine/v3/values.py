"""Contracts for optional values, iterator lifetime and object identity."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from .model import Change, Plan, Scope, one, reads, same, simple


def mutable(expr: ast.AST) -> bool:
    if isinstance(expr, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp)):
        return True
    return isinstance(expr, ast.Call) and ast.unparse(expr.func) in {
        "list",
        "dict",
        "set",
        "bytearray",
        "deque",
        "defaultdict",
    }


def defaults(s: Scope) -> Iterator[Plan]:
    fn = s.fn
    args = fn.args
    bindings = list(
        zip(reversed(args.posonlyargs + args.args), reversed(args.defaults), strict=False)
    )
    bindings += list(zip(args.kwonlyargs, args.kw_defaults, strict=True))
    body = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
    if not body:
        return
    for param, value in bindings:
        if value is None or not mutable(value):
            continue
        name = param.arg
        if not any(reads(stmt, name) for stmt in body):
            continue
        init = f"if {name} is None:\n    {name} = {ast.unparse(value)}"
        yield Plan(
            "fresh-default",
            "可变默认实参在函数定义时只创建一次，改为逐次构造。",
            31,
            (Change(value, "None"), Change(body[0], init, True)),
        )


def _fallback(s: Scope, op: ast.BoolOp) -> Iterator[Plan]:
    left, right = op.values
    if isinstance(left, (ast.BoolOp, ast.Compare)) or (
        isinstance(right, ast.Constant) and isinstance(right.value, bool)
    ):
        return
    if isinstance(left, ast.Call) and ast.unparse(left.func) in {
        "isinstance",
        "all",
        "any",
        "bool",
        "hasattr",
        "issubclass",
    }:
        return
    value = ast.unparse(left)
    if isinstance(left, ast.Name):
        ref, test = value, value
    elif isinstance(left, (ast.Call, ast.Attribute, ast.Subscript)):
        # A property, mapping or factory can be stateful. Read it exactly once.
        ref = s.unit.fresh("value")
        test = f"({ref} := {value})"
    else:
        return
    replacement = f"({ref} if {test} is not None else {ast.unparse(right)})"
    priority = (
        13 if isinstance(s.unit.parents.get(op), (ast.Assign, ast.AnnAssign, ast.Return)) else 8
    )
    yield one(
        "coalesce-none", "仅空值触发回退，并保证原表达式只求值一次。", priority, op, replacement
    )


def _repeated(s: Scope, node: ast.BinOp) -> Iterator[Plan]:
    if not isinstance(node.op, ast.Mult):
        return
    for seq, size in ((node.left, node.right), (node.right, node.left)):
        if not isinstance(seq, ast.List) or len(seq.elts) != 1 or not mutable(seq.elts[0]):
            continue
        counter = s.unit.fresh("index")
        copy = f"[{ast.unparse(seq.elts[0])} for {counter} in range({ast.unparse(size)})]"
        yield one(
            "independent-elements", "列表乘法共享同一可变元素，逐项构造独立对象。", 32, node, copy
        )


def _get(s: Scope, call: ast.Call) -> Iterator[Plan]:
    func = call.func
    if not (isinstance(func, ast.Attribute) and len(call.args) == 2 and not call.keywords):
        return
    if func.attr == "fromkeys" and mutable(call.args[1]):
        key = s.unit.fresh("key")
        expr = f"{{{key}: {ast.unparse(call.args[1])} for {key} in {ast.unparse(call.args[0])}}}"
        yield one("independent-elements", "fromkeys 会共享默认对象，改为按键构造。", 31, call, expr)
    if func.attr != "get" or not mutable(call.args[1]):
        return
    parent = s.unit.parents.get(call)
    aliases = [t for _, t, value in s.bindings if value is call and isinstance(t, ast.Name)]
    consumers = [
        item.func
        for item in s.calls
        if isinstance(item.func, ast.Attribute)
        and (item.func is parent or any(same(item.func.value, name) for name in aliases))
    ]
    if any(
        c.attr in {"append", "extend", "add", "update", "insert", "setdefault"} for c in consumers
    ):
        yield one(
            "store-default",
            "可变缺省值随后被写入，需要同时挂到原映射。",
            30,
            func,
            f"{ast.unparse(func.value)}.setdefault",
        )


def _materialize(s: Scope) -> Iterator[Plan]:
    """Find multiple independent passes over an iterable, not repeated indexing."""
    for param in s.params:
        if param == s.receiver and param in {"self", "cls"}:
            continue
        seen = []
        for stmt in s.fn.body:
            for node in ast.walk(stmt):
                iterable = None
                if isinstance(node, (ast.For, ast.comprehension)):
                    iterable = node.iter
                if (
                    isinstance(node, ast.Call)
                    and node.args
                    and ast.unparse(node.func)
                    in {
                        "sum",
                        "min",
                        "max",
                        "all",
                        "any",
                        "set",
                        "list",
                        "tuple",
                        "dict",
                        "sorted",
                        "enumerate",
                        "iter",
                        "next",
                        "frozenset",
                    }
                ):
                    iterable = node.args[0]
                if isinstance(iterable, ast.Name) and iterable.id == param:
                    seen.append(stmt)
        if (
            len(seen) < 2
            or not seen
            or any(isinstance(t, ast.Name) and t.id == param for _, t, _ in s.bindings)
        ):
            continue
        if any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in s.nodes):
            continue
        yield Plan(
            "reusable-iterable",
            "同一输入被消费多次，在首次遍历前保存可重复读取的序列。",
            18,
            (Change(seen[0], f"{param} = tuple({param})", True),),
        )


def values(s: Scope, intent: set[str]) -> Iterator[Plan]:
    yield from defaults(s)
    yield from _materialize(s)
    for node in s.nodes:
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and len(node.values) == 2:
            yield from _fallback(s, node)
        if isinstance(node, ast.BinOp):
            yield from _repeated(s, node)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            yield from _get(s, node)
            if node.func.attr == "copy" and not node.args and not node.keywords:
                stmt = next((p for p in s.unit.ancestors(node) if isinstance(p, ast.stmt)), None)
                if stmt and simple(node.func.value):
                    mod, imports = s.require("copy", stmt)
                    edit = Change(node, f"{mod}.deepcopy({ast.unparse(node.func.value)})")
                    yield Plan(
                        "deep-snapshot",
                        "浅复制仍共享内部对象，复制嵌套成员。",
                        18 if "identity" in intent else 6,
                        (edit, *imports),
                    )
        if isinstance(node, ast.If) and isinstance(node.test, ast.UnaryOp):
            value = node.test.operand
            if isinstance(node.test.op, ast.Not) and simple(value):
                assigned = any(stmt in node.body and same(t, value) for stmt, t, _ in s.bindings)
                predicate = any(
                    isinstance(stmt, ast.Return)
                    and isinstance(stmt.value, ast.Constant)
                    and isinstance(stmt.value.value, bool)
                    for stmt in node.body
                )
                if assigned or ("missing" in intent and not predicate):
                    yield one(
                        "missing-only",
                        "区分缺失值与合法的假值。",
                        15 if assigned else 6,
                        node.test,
                        f"{ast.unparse(value)} is None",
                    )
