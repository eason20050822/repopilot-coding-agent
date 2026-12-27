"""Composable local edits. A plan contains ordered, non-overlapping AST anchors."""

from __future__ import annotations

import ast
import textwrap
from collections.abc import Iterator
from dataclasses import dataclass

from ..context import Slice
from .evidence import Fact, assignment, module_facts, visible

Function = ast.FunctionDef | ast.AsyncFunctionDef
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


@dataclass(frozen=True)
class Change:
    node: ast.AST
    text: str
    insert: bool = False


@dataclass(frozen=True)
class Plan:
    rule: str
    reason: str
    prior: int
    changes: tuple[Change, ...]

    @property
    def anchor(self) -> ast.AST:
        return self.changes[0].node


def one(rule: str, reason: str, prior: int, node: ast.AST, text: str) -> Plan:
    return Plan(rule, reason, prior, (Change(node, text),))


def same(a: ast.AST, b: ast.AST) -> bool:
    """Expression identity ignoring source position and load/store context."""
    return type(a) is type(b) and ast.unparse(a) == ast.unparse(b)


def simple(node: ast.AST) -> bool:
    return isinstance(node, (ast.Name, ast.Constant)) or (
        isinstance(node, ast.Attribute) and simple(node.value)
    )


def reads(node: ast.AST, name: str) -> bool:
    return any(
        isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id == name
        for n in ast.walk(node)
    )


def local_nodes(root: ast.AST) -> Iterator[ast.AST]:
    """Walk one lexical scope, excluding nested function/class bodies."""
    todo = [root]
    while todo:
        node = todo.pop()
        yield node
        if node is not root and isinstance(node, (*FUNCTIONS, ast.ClassDef, ast.Lambda)):
            continue
        todo.extend(reversed(list(ast.iter_child_nodes(node))))


class Unit:
    def __init__(self, snippet: Slice):
        self.snippet = snippet
        self.source = textwrap.dedent(snippet.text)
        self.tree = ast.parse(self.source)
        nodes = list(ast.walk(self.tree))
        self.parents = {child: node for node in nodes for child in ast.iter_child_nodes(node)}
        self.reserved = {n.id for n in nodes if isinstance(n, ast.Name)}
        self.reserved.update(n.arg for n in nodes if isinstance(n, ast.arg))
        self.annotations = set()
        self.functions = []
        self.summary = module_facts(self.source) if not snippet.name else {}
        for node in nodes:
            if isinstance(node, FUNCTIONS):
                self.functions.append(node)
                if node.returns:
                    self.annotations.update(ast.walk(node.returns))
            if isinstance(node, (ast.arg, ast.AnnAssign)) and node.annotation:
                self.annotations.update(ast.walk(node.annotation))
        self.hits = {line: (f, p) for line, f, p in snippet.hits}

    def ancestors(self, node: ast.AST) -> Iterator[ast.AST]:
        while node in self.parents:
            node = self.parents[node]
            yield node

    def facts(self, fn: Function) -> tuple[Fact, ...]:
        if self.snippet.name:
            return self.snippet.facts
        parent = self.parents.get(fn)
        owner = parent.name + "." if isinstance(parent, ast.ClassDef) else ""
        return visible(self.summary, owner + fn.name, ast.unparse(fn))

    def fresh(self, hint: str) -> str:
        name = "_" + hint
        while name in self.reserved:
            name += "_"
        return name

    def line(self, node: ast.AST) -> int:
        return self.snippet.start + node.lineno - 1


class Scope:
    """Local def/use facts shared by all rule families."""

    def __init__(self, unit: Unit, fn: Function):
        self.unit = unit
        self.fn = fn
        self.nodes = list(local_nodes(fn))
        self.facts = unit.facts(fn)
        self.calls = [n for n in self.nodes if isinstance(n, ast.Call)]
        self.loops = [n for n in self.nodes if isinstance(n, ast.For)]
        self.bindings = [(n, *pair) for n in self.nodes if (pair := assignment(n))]
        self.params = [arg.arg for arg in fn.args.posonlyargs + fn.args.args]
        self.receiver = self.params[0] if self.params else ""
        self.defined = {t.id: v for _, t, v in self.bindings if isinstance(t, ast.Name)}
        self.names = {n.id for n in self.nodes if isinstance(n, ast.Name)}

    def module(self, name: str) -> str:
        for kind, *args in self.facts:
            if kind == "import" and args[0] == name:
                return args[1]
        return ""

    def require(self, name: str, anchor: ast.stmt) -> tuple[str, tuple[Change, ...]]:
        if alias := self.module(name):
            return alias, ()
        alias = self.unit.fresh(name)
        return alias, (Change(anchor, f"import {name} as {alias}", True),)


def rewrite(original: str, unit: Unit, plan: Plan) -> str | None:
    """Splice exact UTF-8 byte ranges, keeping untouched lines and comments intact."""
    if not plan.changes or len(plan.changes) > 24:
        return None
    lines = original.splitlines(keepends=True)
    source = unit.source.splitlines(keepends=True)
    offset = unit.snippet.start - 1
    if "".join(lines[offset : offset + len(source)]) != unit.snippet.text:
        return None
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line.encode()))
    replacements = []
    for change in plan.changes:
        node = change.node
        left, right = node.lineno - 1, node.end_lineno - 1
        if (
            node in unit.annotations
            or not 0 <= left <= right < len(source)
            or right - left > 80
            or len(change.text) > 5000
        ):
            return None
        start_line, end_line = lines[left + offset], lines[right + offset]
        if not start_line.endswith(source[left]) or not end_line.endswith(source[right]):
            return None
        first = len(start_line.encode()) - len(source[left].encode()) + node.col_offset
        last = len(end_line.encode()) - len(source[right].encode()) + node.end_col_offset
        begin = starts[left + offset] + first
        finish = starts[right + offset] + last
        indent = start_line.encode()[:first].decode()
        text = change.text
        if change.insert:
            if not isinstance(node, ast.stmt) or indent.strip():
                return None
            finish = begin
            text += "\n"
        elif left != right and any("#" in line for line in source[left : right + 1]):
            # Do not discard comments embedded within a multiline expression.
            return None
        if "\n" in text:
            if indent.strip():
                return None
            text = text.replace("\n", "\n" + indent)
        replacements.append((begin, finish, text.encode()))
    raw = original.encode()
    boundary = len(raw)
    for start, end, payload in sorted(replacements, reverse=True):
        if end > boundary or start > end or start == end == boundary:
            return None
        raw = raw[:start] + payload + raw[end:]
        boundary = start
    return raw.decode()
