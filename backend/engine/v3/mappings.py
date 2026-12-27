"""Infer key transformations and cache dependencies from repeated accesses."""

from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass

_READERS = {"get", "setdefault"}
_REMOVERS = {"pop", "discard", "remove"}
_CANONICAL = {"lower", "casefold", "upper", "strip", "lstrip", "rstrip", "title"}


@dataclass(frozen=True)
class Access:
    owner: str
    key: ast.expr
    mode: str
    site: ast.AST


def accesses(nodes: list[ast.AST]) -> Iterator[Access]:
    for node in nodes:
        if isinstance(node, ast.Subscript) and not isinstance(node.slice, ast.Slice):
            mode = (
                "read"
                if isinstance(node.ctx, ast.Load)
                else ("remove" if isinstance(node.ctx, ast.Del) else "store")
            )
            ref, key = node.value, node.slice
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in _READERS | _REMOVERS
            and node.args
        ):
            mode = "read" if node.func.attr in _READERS else "remove"
            ref, key = node.func.value, node.args[0]
        elif (
            isinstance(node, ast.Compare)
            and len(node.ops) == 1
            and isinstance(node.ops[0], (ast.In, ast.NotIn))
        ):
            mode = "read"
            ref, key = node.comparators[0], node.left
        else:
            continue
        if (
            isinstance(ref, ast.Attribute)
            and isinstance(ref.value, ast.Name)
            and ref.value.id == "self"
        ):
            yield Access(ref.attr, key, mode, node)


def _normalizer(expr: ast.expr, params: set[str]) -> tuple[str, ...]:
    chain = []
    while (
        isinstance(expr, ast.Call)
        and isinstance(expr.func, ast.Attribute)
        and expr.func.attr in _CANONICAL
        and not expr.args
        and not expr.keywords
    ):
        chain.append(expr.func.attr)
        expr = expr.func.value
    if not isinstance(expr, ast.Name) or expr.id not in params:
        return ()
    return tuple(reversed(chain))


def mapping_facts(obj: ast.ClassDef) -> Iterator[tuple[str, ...]]:
    """Extract a projection only on agreement. Never copy arbitrary call text."""
    transforms = defaultdict(set)
    derived_keys = defaultdict(set)
    derived = set()
    for fn in obj.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        params = {arg.arg for arg in fn.args.args + fn.args.posonlyargs}
        bindings = {
            n.targets[0].id: n.value
            for n in fn.body
            if isinstance(n, ast.Assign)
            and len(n.targets) == 1
            and isinstance(n.targets[0], ast.Name)
        }
        operations = list(accesses(list(ast.walk(fn))))[:100]
        for op in operations:
            key = op.key
            if isinstance(key, ast.Name):
                key = bindings.get(key.id, key)
            if shape := _normalizer(key, params):
                transforms[op.owner].add(shape)
            elif (
                isinstance(key, ast.Call)
                and isinstance(key.func, (ast.Name, ast.Attribute))
                and not key.keywords
                and len(key.args) == 1
                and isinstance(key.args[0], ast.Name)
                and key.args[0].id in params
            ):
                derived_keys[op.owner].add(ast.unparse(key.func))
        # A derived map is both read and filled by this method, and its
        # computation depends on another map at the same key.
        writes = {
            (op.owner, op.key.id)
            for op in operations
            if op.mode == "store" and isinstance(op.key, ast.Name)
        }
        reads = {
            (op.owner, op.key.id)
            for op in operations
            if op.mode == "read" and isinstance(op.key, ast.Name)
        }
        for destination, key in sorted(writes & reads):
            for source, used in sorted(reads - writes):
                if used == key and source != destination:
                    derived.add((source, destination))
    for name, patterns in transforms.items():
        if len(patterns) == 1:
            yield ("key-transform", name, *next(iter(patterns)))
    for source, cache in sorted(derived):
        yield "dependent", source, cache
    for name, helpers in derived_keys.items():
        if len(helpers) == 1 and name not in transforms:
            yield "key-function", name, next(iter(helpers))
