"""Fault localization with one vote per test and bounded module summaries."""

from __future__ import annotations

import ast
import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Iterator

from backend.indexer.analysis import Symbol
from backend.sandbox.runner import Spectrum

from .intent import concepts
from .mappings import mapping_facts
from .salience import relevance

Fact = tuple[str, ...]
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def ochiai(failing: int, passing: int, total: int) -> float:
    """A line hit by all and only the failing tests gets 1."""
    if not 0 < failing <= total or passing < 0:
        return 0.0
    return failing / math.sqrt(total * (failing + passing))


def prioritize(
    symbols: list[Symbol],
    spectrum: Spectrum,
    total: int,
    visited: tuple[str, ...],
    focus: str,
    files: dict[str, str],
    issue: str,
    trace: str,
) -> list[Symbol]:
    """Combine reciprocal lexical rank with peak failed-test overlap."""
    rows = {path: sorted(hits) for path, hits in spectrum.items()}
    scores = {}
    matches = concepts(issue)
    by_path: dict[str, list[str]] = {}
    for position, symbol in enumerate(symbols):
        lines = rows.get(symbol.path, [])
        start = bisect_left(lines, symbol.start)
        end = bisect_right(lines, symbol.end)
        peak = max(
            (ochiai(*spectrum[symbol.path][line], total) for line in lines[start:end]),
            default=0.0,
        )
        bonus = 1.1 / (1 + position * 0.55)
        if position < 64 or peak:
            if symbol.path not in by_path:
                by_path[symbol.path] = files[symbol.path].splitlines()
            source = by_path[symbol.path]
            body = "\n".join(source[symbol.start - 1 : min(symbol.end, symbol.start + 120)])
            bonus += relevance(body[:5500], matches, trace)
        # Retain a slot for a second hypothesis on the previous target, while
        # exploring other executed symbols before the rest of the old context.
        if symbol.id == focus:
            bonus += 1.25
        elif symbol.id in visited:
            bonus -= 3.5
        scores[symbol.id] = 3 * peak + bonus
    return sorted(symbols, key=lambda s: -scores[s.id])


def assignment(node: ast.AST) -> tuple[ast.expr, ast.expr] | None:
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        return node.targets[0], node.value
    if isinstance(node, ast.AnnAssign) and node.value is not None:
        return node.target, node.value
    return None


def field(node: ast.AST, receiver: str) -> str:
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        if node.value.id == receiver:
            return node.attr
    return ""


def _summary(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> Iterator[Fact]:
    params = fn.args.posonlyargs + fn.args.args
    if not params or len(fn.body) > 100:
        return
    receiver = params[0].arg
    popped: dict[str, str] = {}
    for stmt in fn.body:
        if isinstance(stmt, ast.Return):
            value = stmt.value
            if isinstance(value, ast.Call) and len(value.args) == 1:
                if ast.unparse(value.func).split(".")[-1] != "MappingProxyType":
                    continue
                value = value.args[0]
            if exposed := field(value, receiver):
                yield "exposed", exposed
        if pair := assignment(stmt):
            left, right = pair
            if fn.name == "__init__" and (attr := field(left, receiver)):
                if isinstance(right, (ast.Dict, ast.List, ast.Set)):
                    yield "container", attr, type(right).__name__.lower()
                if isinstance(right, ast.Call) and isinstance(right.func, ast.Name):
                    yield "container", attr, right.func.id
            if isinstance(right, ast.Call) and isinstance(right.func, ast.Attribute):
                # A public inverse is useful only if it cleans another index
                # using the removed value, not merely by sharing an argument.
                if (
                    right.func.attr == "pop"
                    and len(params) == 2
                    and isinstance(left, ast.Name)
                    and right.args
                    and ast.unparse(right.args[0]) == params[1].arg
                    and (attr := field(right.func.value, receiver))
                ):
                    popped[left.id] = attr
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
            call = stmt.value
            if isinstance(call.func, ast.Attribute) and (other := field(call.func.value, receiver)):
                reads = {v.id for v in ast.walk(call) if isinstance(v, ast.Name)}
                for value, attr in popped.items():
                    if value in reads and len(params) == 2 and params[1].arg in reads:
                        yield "inverse", attr, other, fn.name
    for node in ast.walk(fn):
        if not (pair := assignment(node)):
            continue
        left, right = pair
        if not (
            isinstance(left, ast.Subscript)
            and isinstance(left.slice, ast.Name)
            and (attr := field(left.value, receiver))
            and isinstance(right, ast.Call)
            and len(right.args) == 1
            and ast.unparse(right.func).split(".")[-1] in {"create_task", "ensure_future"}
        ):
            continue
        coro = right.args[0]
        if isinstance(coro, ast.Call) and (method := field(coro.func, receiver)):
            for i, argument in enumerate(coro.args):
                if isinstance(argument, ast.Name) and argument.id == left.slice.id:
                    yield "task-owner", method, attr, str(i)


def _delimiters(fn: ast.AST) -> Iterator[Fact]:
    """Infer quote/bracket pairs checked on the same expression by a parser."""
    boundaries: dict[tuple[str, str], set[str]] = defaultdict(set)
    for call in ast.walk(fn):
        if not (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and call.func.attr in {"startswith", "endswith"}
            and len(call.args) == 1
            and isinstance(call.args[0], ast.Constant)
            and isinstance(call.args[0].value, str)
            and len(call.args[0].value) == 1
        ):
            continue
        key = ast.unparse(call.func.value), call.func.attr
        boundaries[key].add(call.args[0].value)
    for (value, method), symbols in boundaries.items():
        ends = boundaries.get((value, "endswith"), set())
        if method == "startswith" and len(symbols) == len(ends) == 1:
            yield "pair", next(iter(symbols)), next(iter(ends))


def module_facts(source: str) -> dict[str, tuple[Fact, ...]]:
    """Classify a bounded set of relationships, with no hidden source snippets."""
    result: dict[str, list[Fact]] = defaultdict(list)
    try:
        tree = ast.parse(source)
        for node in tree.body:
            if isinstance(node, _FUNCTIONS):
                result[""].extend(_delimiters(node))
            if isinstance(node, ast.ClassDef):
                result[node.name].extend(mapping_facts(node))
                for method in node.body:
                    if isinstance(method, _FUNCTIONS):
                        result[node.name].extend(_summary(method))
            if isinstance(node, ast.Import):
                for name in node.names:
                    if name.name in {"re", "asyncio", "codecs", "copy", "itertools", "math"}:
                        result[""].append(("import", name.name, name.asname or name.name))
    except (SyntaxError, ValueError, RecursionError):
        return {}
    return {name: tuple(dict.fromkeys(facts))[:64] for name, facts in result.items()}


def visible(facts: dict[str, tuple[Fact, ...]], qualname: str, text: str) -> tuple[Fact, ...]:
    owner, _, method = qualname.rpartition(".")
    relevant = []
    for fact in facts.get(owner, ()) if owner else ():
        if fact[0] == "task-owner":
            if fact[1] != method:
                continue
        elif f".{fact[1]}" not in text:
            continue
        relevant.append(fact)
    for fact in facts.get("", ()):
        if (fact[0] == "pair" and ".split(" in text) or (
            fact[0] == "import" and f"{fact[2]}." in text
        ):
            relevant.append(fact)
    return tuple(f for f in relevant if sum(map(len, f)) < 160)[:12]
