"""Ownership of delayed writes, and compensation of confirmed inverse operations."""

from __future__ import annotations

import ast
import textwrap
from collections.abc import Iterator

from .evidence import assignment, field
from .model import Change, Plan, Scope, one, simple


def _registered(s: Scope) -> Iterator[Plan]:
    if not isinstance(s.fn, ast.AsyncFunctionDef):
        return
    for kind, *args in s.facts:
        if kind != "task-owner" or s.fn.name != args[0] or len(s.params) <= int(args[2]) + 1:
            continue
        slot, key = args[1], s.params[int(args[2]) + 1]
        owner = f"{s.receiver}.{slot}"
        cleanup = []
        writes = []
        waits = [n.lineno for n in s.nodes if isinstance(n, ast.Await)]
        for stmt in s.nodes:
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call = stmt.value
                if (
                    ast.unparse(call.func) == f"{owner}.pop"
                    and call.args
                    and ast.unparse(call.args[0]) == key
                ):
                    cleanup.append(stmt)
            if not (pair := assignment(stmt)) or not isinstance(pair[0], ast.Subscript):
                continue
            target, value = pair
            if not (field(target.value, s.receiver) and ast.unparse(target.slice) == key):
                continue
            if ast.unparse(target.value) == owner:
                continue
            if not any(line <= stmt.end_lineno for line in waits):
                continue
            writes.append((stmt, value))
        if not cleanup or not waits or len(writes) > 5:
            continue
        module, imports = s.require("asyncio", s.fn.body[0])
        check = f"if {owner}.get({key}) is {module}.current_task():\n    "
        changes = []
        for stmt, value in writes:
            if isinstance(value, ast.Await):
                # Check the identity after resumption, not before suspending.
                result = s.unit.fresh("resolved")
                target = assignment(stmt)[0]
                action = f"{result} = {ast.unparse(value)}\n{check}{ast.unparse(target)} = {result}"
            else:
                action = check + ast.unparse(stmt)
            changes.append(Change(stmt, action))
        changes += [Change(stmt, check + ast.unparse(stmt)) for stmt in cleanup]
        yield Plan(
            "task-ownership",
            "异步结果与清理操作都需确认当前任务仍持有原注册槽。",
            33,
            (*changes, *imports),
        )


def _batches(s: Scope) -> Iterator[list[tuple[ast.For, ast.Call, str]]]:
    inverses = {
        (int(line), method): inverse
        for kind, line, method, inverse in (f for f in s.facts if len(f) == 4)
        if kind == "compensate"
    }
    if not inverses:
        return
    group = []
    for stmt in s.fn.body:
        if (
            isinstance(stmt, ast.For)
            and not stmt.orelse
            and len(stmt.body) == 1
            and isinstance(stmt.body[0], ast.Expr)
        ):
            call = stmt.body[0].value
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and simple(call.func.value)
                and len(call.args) == 2
                and not call.keywords
                and all(isinstance(arg, ast.Name) for arg in call.args)
                and (undo := inverses.get((s.unit.line(call), call.func.attr)))
            ):
                group.append((stmt, call, undo))
                continue
        if group:
            yield group
            group = []
    if group:
        yield group


def _atomic(s: Scope) -> Iterator[Plan]:
    for group in _batches(s):
        stack = s.unit.fresh("undo")
        helper = s.unit.fresh("ExitStack")
        changes = []
        for i, (stmt, call, undo) in enumerate(group):
            arguments = ", ".join(ast.unparse(arg) for arg in call.args)
            inverse = f"{ast.unparse(call.func.value)}.{undo}"
            action = textwrap.indent(ast.unparse(stmt), "    ")
            action += f"\n        {stack}.callback({inverse}, {arguments})"
            if i == 0:
                action = (
                    f"from contextlib import ExitStack as {helper}\nwith {helper}() as {stack}:\n"
                    + action
                )
            if i == len(group) - 1:
                action += f"\n    {stack}.pop_all()"
            changes.append(Change(stmt, action))
        yield Plan(
            "compensating-batch",
            "根据同一字段的相反增减操作推导逆方法。每次成功后登记补偿，异常时按逆序执行。",
            32,
            tuple(changes),
        )


def lifetime(s: Scope, intent: set[str]) -> Iterator[Plan]:
    yield from _registered(s)
    if "atomic" in intent:
        yield from _atomic(s)
    for call in s.calls:
        if not isinstance(call.func, ast.Attribute) or call.func.attr != "gather":
            continue
        if s.module("asyncio") != ast.unparse(call.func.value):
            continue
        if isinstance(s.unit.parents.get(call), ast.Expr) and isinstance(
            s.fn, ast.AsyncFunctionDef
        ):
            yield one(
                "await-batch",
                "等待已启动的并发批次完成，向调用者传播异常。",
                27,
                call,
                f"await {ast.unparse(call)}",
            )
