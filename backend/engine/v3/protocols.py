"""Standard-library contracts independent of project vocabulary."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from .model import Change, Plan, Scope, one, same, simple


def _ordered_unique(s: Scope, call: ast.Call) -> Iterator[Plan]:
    if ast.unparse(call.func) not in {"set", "frozenset"} or len(call.args) != 1:
        return
    parent = s.unit.parents.get(call)
    if not (
        isinstance(parent, (ast.For, ast.comprehension))
        and parent.iter is call
        or isinstance(parent, ast.Call)
        and ast.unparse(parent.func) in {"list", "tuple"}
    ):
        return
    yield one(
        "ordered-unique",
        "集合没有插入顺序契约，使用保留首次出现次序的键视图。",
        26,
        call,
        f"dict.fromkeys({ast.unparse(call.args[0])})",
    )


def _members(s: Scope, node: ast.If) -> Iterator[Plan]:
    test = node.test
    negated = isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)
    call = test.operand if negated else test
    if not (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "get"
        and len(call.args) == 1
        and not call.keywords
        and simple(call.func.value)
        and simple(call.args[0])
    ):
        return
    key, owner = ast.unparse(call.args[0]), ast.unparse(call.func.value)
    member = "not in" if negated else "in"
    reuse = any(
        isinstance(n, ast.Subscript)
        and same(n.value, call.func.value)
        and same(n.slice, call.args[0])
        for stmt in node.body
        for n in ast.walk(stmt)
    )
    yield one(
        "test-membership",
        "键存在时对应值也可能为假，按键是否存在判断。",
        23 if reuse else 13,
        test,
        f"{key} {member} {owner}",
    )
    yield one(
        "nullable-lookup",
        "查找结果仅为 None 时视为缺失。",
        13,
        test,
        f"{ast.unparse(call)} is {'' if negated else 'not '}None",
    )


def _shared(s: Scope, node: ast.Await) -> Iterator[Plan]:
    """Cancellation of one waiter should not cancel shared outstanding work."""
    task = node.value
    origin = s.defined.get(task.id) if isinstance(task, ast.Name) else task
    if not isinstance(origin, ast.Subscript) or not isinstance(origin.value, ast.Attribute):
        return
    created = any(
        isinstance(left, ast.Subscript)
        and same(left.value, origin.value)
        and isinstance(right, ast.Call)
        and ast.unparse(right.func).split(".")[-1] in {"create_task", "ensure_future"}
        for _, left, right in s.bindings
    )
    if not created:
        return
    mod, imports = s.require("asyncio", s.fn.body[0])
    shield = Change(task, f"{mod}.shield({ast.unparse(task)})")
    yield Plan(
        "isolate-waiter", "多个调用方等待同一任务，隔离单个等待方的取消。", 27, (shield, *imports)
    )


def _eager(s: Scope, stmt: ast.stmt, value: ast.Call) -> Iterator[Plan]:
    if not (
        isinstance(value.func, ast.Attribute)
        and value.func.attr == "setdefault"
        and len(value.args) == 2
        and isinstance(value.args[1], ast.Call)
        and simple(value.func.value)
        and simple(value.args[0])
    ):
        return
    default = value.args[1]
    if ast.unparse(default.func).split(".")[-1] not in {"create_task", "ensure_future"}:
        return
    if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
        return
    table, key = ast.unparse(value.func.value), ast.unparse(value.args[0])
    target = ast.unparse(stmt.targets[0])
    text = (
        f"if {key} not in {table}:\n    {table}[{key}] = {ast.unparse(default)}\n"
        f"{target} = {table}[{key}]"
    )
    yield one("lazy-task", "setdefault 提前计算参数，命中时不应启动额外任务。", 31, stmt, text)


def _time(s: Scope, node: ast.Attribute) -> Iterator[Plan]:
    if node.attr != "seconds" or not isinstance(node.ctx, ast.Load):
        return
    value = node.value
    delta = s.defined.get(value.id, value) if isinstance(value, ast.Name) else value
    if isinstance(delta, ast.BinOp) and isinstance(delta.op, ast.Sub):
        yield one(
            "duration-total",
            "时间差的 seconds 分量会丢失天数和微秒，使用完整秒数。",
            29,
            node,
            f"({ast.unparse(value)}).total_seconds()",
        )


def _number(s: Scope, node: ast.Call, intent: set[str]) -> Iterator[Plan]:
    if ast.unparse(node.func) != "isinstance" or len(node.args) != 2:
        return
    value, categories = node.args
    if not (isinstance(categories, ast.Tuple) and simple(value)):
        return
    if {ast.unparse(n) for n in categories.elts} != {"float", "int"}:
        return
    number = ast.unparse(value)
    yield one(
        "number-not-bool",
        "数值联合类型也接受布尔值，显式排除布尔子类。",
        19,
        node,
        f"({ast.unparse(node)} and not isinstance({number}, bool))",
    )
    if "invalid" in intent:
        mod, imports = s.require("math", s.fn.body[0])
        finite = (
            f"(type({number}) is int or (type({number}) is float and {mod}.isfinite({number})))"
        )
        yield Plan(
            "finite-numbers",
            "限制为整数或有限浮点数，并避免把任意精度整数转成浮点。",
            16,
            (Change(node, finite), *imports),
        )


def protocols(s: Scope, intent: set[str]) -> Iterator[Plan]:
    for stmt, _, value in s.bindings:
        if isinstance(value, ast.Call):
            yield from _eager(s, stmt, value)
    for node in s.nodes:
        if isinstance(node, ast.If):
            yield from _members(s, node)
        if isinstance(node, ast.Attribute):
            yield from _time(s, node)
        if isinstance(node, ast.Call):
            yield from _ordered_unique(s, node)
            yield from _number(s, node, intent)
            if isinstance(node.func, ast.Attribute) and node.func.attr == "split":
                if (
                    len(node.args) == 1
                    and isinstance(node.args[0], ast.Constant)
                    and node.args[0].value == " "
                    and not node.keywords
                ):
                    yield one(
                        "whitespace-runs",
                        "空白分词需要处理连续空白和制表符。",
                        18,
                        node,
                        f"{ast.unparse(node.func)}()",
                    )
        if isinstance(node, ast.Await):
            yield from _shared(s, node)
