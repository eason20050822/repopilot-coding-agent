"""Structural repair hypotheses added after the first regression run.

Operate only on the selected production context. A pattern describes a
relationship between AST nodes, never the name of a benchmark project.
"""

from __future__ import annotations

import ast
import re
from collections import defaultdict
from collections.abc import Iterator

from .operators import Edit, _expr

Function = ast.FunctionDef | ast.AsyncFunctionDef


def signatures(trees: list[ast.Module]) -> dict[str, tuple[str, ...]]:
    """Only use unambiguous, visible positional signatures."""
    observed: dict[str, set[tuple[str, ...]]] = defaultdict(set)
    for tree in trees:
        for fn in ast.walk(tree):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names = [a.arg for a in fn.args.posonlyargs + fn.args.args]
                if names and names[0] in {"self", "cls"}:
                    names.pop(0)
                observed[fn.name].add(tuple(names))
    return {name: next(iter(values)) for name, values in observed.items() if len(values) == 1}


def _align(call: ast.Call, parameters: dict[str, tuple[str, ...]]) -> Iterator[Edit]:
    if not 2 <= len(call.args) <= 8 or call.keywords:
        return
    if not all(isinstance(a, ast.Name) for a in call.args):
        return
    name = ast.unparse(call.func).split(".")[-1]
    expected = parameters.get(name, ())[: len(call.args)]
    actual = tuple(ast.unparse(a) for a in call.args)
    if actual != expected and sorted(actual) == sorted(expected):
        replacement = f"{ast.unparse(call.func)}({', '.join(expected)})"
        yield Edit(
            call,
            replacement,
            24,
            "align-arguments",
            "调用方传入的同名参数与被调方签名顺序不一致，按签名重新排列。",
        )


def _call_edits(node: ast.Call, parameters: dict[str, tuple[str, ...]]) -> Iterator[Edit]:
    yield from _align(node, parameters)
    name = ast.unparse(node.func)
    args = node.args
    if node.keywords or not args:
        return
    first = args[0]
    if name == "int" and isinstance(first, ast.BinOp) and isinstance(first.op, ast.Div):
        yield Edit(
            node,
            f"({_expr(first.left)} // {_expr(first.right)})",
            19,
            "floor-div",
            "先做浮点除法再转整数会损失精度，负数截断方向也不同。",
        )
    if name == "isinstance" and len(args) == 2 and ast.unparse(args[1]) == "int":
        yield Edit(
            node,
            f"(type({_expr(first)}) is int)",
            17,
            "strict-int",
            "布尔值是整数的子类，严格的整数输入需要单独区分。",
        )
    if name.rsplit(".", 1)[-1] == "Decimal" and isinstance(first, ast.Call):
        if ast.unparse(first.func) == "float" and len(first.args) == 1:
            yield Edit(
                first,
                _expr(first.args[0]),
                23,
                "decimal-text",
                "直接把十进制文本传给 Decimal，避免二进制浮点中转。",
            )
    if name == "copy.copy":
        yield Edit(
            node.func,
            "copy.deepcopy",
            19,
            "deep-snapshot",
            "浅拷贝仍共享内部可变值，保存独立快照。",
        )
    if not isinstance(node.func, ast.Attribute):
        return
    owner = _expr(node.func.value)
    if node.func.attr == "get" and len(args) == 2 and isinstance(args[1], ast.Call):
        factory = ast.unparse(args[1].func).split(".")[-1]
        if factory in {"Lock", "RLock", "Event", "Semaphore", "list", "dict", "set"}:
            yield Edit(
                node.func,
                f"{owner}.setdefault",
                18,
                "persistent-default",
                "get 返回的默认对象不会写入字典，后续访问无法复用。",
            )
    if name == "asyncio.as_completed" and len(args) == 1:
        yield Edit(
            node,
            ast.unparse(first),
            17,
            "submission-order",
            "保留已创建任务的并发执行，按提交顺序收集结果。",
        )


def _function_edits(fn: Function, fields: tuple[str, ...], issue: str) -> Iterator[Edit]:
    canonical: dict[str, str] = {}
    for stmt in fn.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
            if isinstance(target, ast.Attribute) and isinstance(
                stmt.value, (ast.List, ast.Dict, ast.Set)
            ):
                if fn.name != "__init__" and not getattr(
                    stmt.value, "elts", getattr(stmt.value, "keys", [])
                ):
                    yield Edit(
                        stmt,
                        f"{_expr(target)}.clear()",
                        15,
                        "clear-in-place",
                        "原地清空容器，让已有观察者继续持有同一个对象。",
                    )
            if isinstance(target, ast.Name) and isinstance(stmt.value, ast.Call):
                call = stmt.value
                attr = ast.unparse(call.func).rsplit(".", 1)[-1]
                if (
                    len(call.args) == 1
                    and isinstance(call.args[0], ast.Name)
                    and re.search(r"canonical|normali[sz]e|(?:^|_)key(?:_|$)", attr, re.I)
                ):
                    canonical[call.args[0].id] = target.id
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            call = stmt.value
            if isinstance(call.func, ast.Attribute) and call.func.attr in {
                "pop",
                "discard",
                "remove",
            }:
                if call.args and isinstance(call.args[0], ast.Name):
                    key = canonical.get(call.args[0].id)
                    if key:
                        yield Edit(
                            call.args[0],
                            key,
                            17,
                            "canonical-key",
                            "失效时复用同一函数中已规范化的键。",
                        )
        if isinstance(stmt, ast.For) and isinstance(stmt.iter, ast.Attribute):
            if isinstance(stmt.target, ast.Name) and any(
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name)
                and n.func.id == stmt.target.id
                for n in ast.walk(stmt)
            ):
                yield Edit(
                    stmt.iter,
                    f"tuple({_expr(stmt.iter)})",
                    19,
                    "snapshot-iteration",
                    "回调可能改变订阅集合，迭代起始时的只读快照。",
                )
        if isinstance(stmt, ast.Return) and isinstance(stmt.value, ast.Tuple):
            keys = [ast.unparse(v) for v in stmt.value.elts]
            if keys and all(k.startswith("self.") for k in keys):
                for field in fields:
                    missing = f"self.{field}"
                    if missing not in keys and re.search(rf"\b{re.escape(field)}\b", issue, re.I):
                        yield Edit(
                            stmt.value,
                            f"({', '.join([*keys, missing])})",
                            15,
                            "key-dimension",
                            "复合键遗漏了问题描述中提到的实例字段。",
                        )


def semantic_edits(
    tree: ast.Module, parameters: dict[str, tuple[str, ...]], fields: tuple[str, ...], issue: str
) -> Iterator[Edit]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            yield from _call_edits(node, parameters)
            if isinstance(node.func, ast.Name) and node.func.id == "sorted":
                for keyword in node.keywords:
                    value = keyword.value
                    if (
                        keyword.arg == "key"
                        and isinstance(value, ast.Lambda)
                        and isinstance(value.body, ast.Tuple)
                    ):
                        for tie in value.body.elts[1:]:
                            if isinstance(tie, ast.UnaryOp) and isinstance(tie.op, ast.USub):
                                yield Edit(
                                    tie,
                                    _expr(tie.operand),
                                    13,
                                    "tie-order",
                                    "保持主排序值不变，修正相同主值时的次序。",
                                )
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield from _function_edits(node, fields, issue)
