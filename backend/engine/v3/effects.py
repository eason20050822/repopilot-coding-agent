"""Summarize methods that commit one additive update after validation."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from dataclasses import dataclass

from .evidence import Fact, assignment, field


@dataclass(frozen=True)
class Effect:
    container: str
    key_arg: int
    amount_arg: int
    direction: int

    def inverse(self) -> Effect:
        return Effect(self.container, self.key_arg, self.amount_arg, -self.direction)


def _getters(methods: list[ast.FunctionDef]) -> dict[str, str]:
    result = {}
    for fn in methods:
        params = fn.args.posonlyargs + fn.args.args
        if len(params) != 2 or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return):
            continue
        value = fn.body[0].value
        if (
            isinstance(value, ast.Subscript)
            and ast.unparse(value.slice) == params[1].arg
            and (name := field(value.value, params[0].arg))
        ):
            result[fn.name] = name
    return result


def _effect(fn: ast.FunctionDef, getters: dict[str, str]) -> Effect | None:
    params = [arg.arg for arg in fn.args.posonlyargs + fn.args.args]
    if (
        len(params) != 3
        or fn.args.vararg
        or fn.args.kwarg
        or fn.args.kwonlyargs
        or fn.decorator_list
    ):
        return None
    receiver, *arguments = params
    local = {}
    for stmt in fn.body[:-1]:
        if (
            isinstance(stmt, ast.If)
            and not stmt.orelse
            and all(isinstance(n, ast.Raise) for n in stmt.body)
        ):
            expr = stmt.test
        elif (pair := assignment(stmt)) and isinstance(pair[0], ast.Name):
            if pair[0].id in params:
                return None
            local[pair[0].id] = expr = pair[1]
        else:
            return None
        if any(
            isinstance(n, ast.Call) and field(n.func, receiver) not in getters
            for n in ast.walk(expr)
        ):
            return None
    last = fn.body[-1]
    if isinstance(last, ast.AugAssign):
        target, op, amount = last.target, last.op, last.value
    elif pair := assignment(last):
        target, expr = pair
        if isinstance(expr, ast.Name):
            expr = local.get(expr.id)
        if not isinstance(expr, ast.BinOp):
            return None
        op, amount = expr.op, expr.right
        old = expr.left
        if ast.unparse(old) != ast.unparse(target):
            if not (
                isinstance(target, ast.Subscript)
                and isinstance(old, ast.Call)
                and len(old.args) == 1
                and field(old.func, receiver) in getters
                and getters[field(old.func, receiver)] == field(target.value, receiver)
                and ast.unparse(old.args[0]) == ast.unparse(target.slice)
            ):
                return None
    else:
        return None
    if not (
        isinstance(target, ast.Subscript)
        and (container := field(target.value, receiver))
        and isinstance(target.slice, ast.Name)
        and isinstance(amount, ast.Name)
        and isinstance(op, (ast.Add, ast.Sub))
        and {target.slice.id, amount.id} == set(arguments)
    ):
        return None
    return Effect(
        container,
        arguments.index(target.slice.id),
        arguments.index(amount.id),
        1 if isinstance(op, ast.Add) else -1,
    )


def inverse_methods(source: str) -> dict[str, str]:
    result = {}
    try:
        for obj in ast.parse(source).body:
            if not isinstance(obj, ast.ClassDef):
                continue
            methods = [n for n in obj.body if isinstance(n, ast.FunctionDef)]
            getters = _getters(methods)
            operations = {}
            for method in methods:
                if effect := _effect(method, getters):
                    operations.setdefault(effect, []).append(method.name)
            for effect, names in operations.items():
                partners = operations.get(effect.inverse(), ())
                if len(names) == len(partners) == 1:
                    result[f"{obj.name}.{names[0]}"] = partners[0]
    except (ValueError, SyntaxError, RecursionError):
        return {}
    return result


def compensations(
    symbol_id: str, calls: list, files: dict[str, str], cache: dict[str, dict[str, str]]
) -> Iterator[Fact]:
    for edge in calls:
        if edge.source != symbol_id:
            continue
        path, _, name = edge.target.partition(":")
        if path not in files or "." not in name:
            continue
        if path not in cache:
            if len(cache) >= 12:
                continue
            cache[path] = inverse_methods(files[path])
        if inverse := cache[path].get(name):
            yield "compensate", str(edge.line), name.split(".")[-1], inverse
