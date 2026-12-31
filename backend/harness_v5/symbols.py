"""A bounded inventory shared by the tracer and the editor. All offsets are UTF-8 bytes."""

from __future__ import annotations

import ast
import hashlib
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath

from backend.sandbox.patch import _check_path

FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
LOOP = (ast.For, ast.AsyncFor)
SIMPLE = (
    ast.Assign,
    ast.AnnAssign,
    ast.AugAssign,
    ast.Return,
    ast.Expr,
    ast.Raise,
    ast.Pass,
    ast.Continue,
    ast.Break,
    ast.Delete,
    ast.Assert,
)


def fingerprint(*parts: str) -> str:
    return hashlib.sha256(b"\0".join(p.encode("utf-8") for p in parts)).hexdigest()


def span(text: str, node: ast.AST) -> tuple[int, int]:
    """Use CPython's byte columns even for multibyte identifiers."""
    lines = text.encode().split(b"\n")
    start = sum(len(s) + 1 for s in lines[: node.lineno - 1])
    end = start + sum(len(s) + 1 for s in lines[node.lineno - 1 : node.end_lineno - 1])
    return start + node.col_offset, end + node.end_col_offset


def segment(text: str, node: ast.AST) -> str:
    a, b = span(text, node)
    return text.encode()[a:b].decode()


def _label(node: ast.stmt) -> str:
    if isinstance(node, ast.Assign | ast.AnnAssign | ast.AugAssign):
        target = node.targets[0] if isinstance(node, ast.Assign) else node.target
        if isinstance(target, ast.Name):
            return target.id
        if isinstance(target, ast.Attribute):
            return target.attr
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
        call = node.value.func
        if isinstance(call, ast.Attribute):
            return call.attr
        if isinstance(call, ast.Name):
            return call.id
    return type(node).__name__.lower()


@dataclass(frozen=True)
class Site:
    tag: str
    symbol: str
    path: str
    node: ast.stmt
    field: str
    sibling: ast.stmt | None
    signature: str
    source: str
    snapshot: str

    @property
    def target(self) -> ast.AST:
        return getattr(self.node, self.field) if self.field else self.node

    def locator(self) -> dict:
        return {
            "site": self.tag,
            "symbol": self.symbol,
            "signature": self.signature,
            "original": self.source,
            "snapshot": self.snapshot,
        }


def _role(node: ast.stmt) -> str | None:
    if isinstance(node, (ast.If, ast.While, ast.Assert)):
        return "test"
    if isinstance(node, LOOP):
        return "iter"
    if isinstance(node, (ast.Assign, ast.Return, ast.AnnAssign, ast.AugAssign)) and node.value:
        return "value"
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        return None  # includes docstrings
    return "" if isinstance(node, SIMPLE) else None


class Symbols:
    """Names resolve within a single immutable snapshot. Never search other files on a miss."""

    def __init__(self, files: dict[str, str]):
        if not files or sum(map(len, files.values())) > 12_000:
            raise ValueError("Expected a bounded source snapshot")
        if sum(len(text.splitlines()) for text in files.values()) > 240:
            raise ValueError("Maximum source length exceeded")
        self.files = dict(sorted(files.items()))
        self.index: dict[str, Site] = {}
        self.lines: dict[str, dict[int, list[str]]] = {}
        self.functions: dict[str, dict] = {}
        self._seen: Counter = Counter()
        self._snapshots = {path: fingerprint(text) for path, text in self.files.items()}
        if len({p.casefold() for p in self.files}) != len(files):
            raise ValueError("Aliased paths")
        for path, text in self.files.items():
            _check_path(path)
            if PurePosixPath(path).as_posix() != path or "\r" in text:
                raise ValueError("Use canonical relative paths and LF source")
            self.lines[path] = {}
            self._walk(path, ast.parse(text), "", "", "")
        if not self.index:
            raise ValueError("No editable function body")

    def _walk(self, path: str, parent: ast.AST, context: str, owner: str, route: str):
        for field, group in ast.iter_fields(parent):
            children = group if isinstance(group, list) else [group]
            for pos, node in enumerate(children):
                if not isinstance(node, ast.AST):
                    continue
                location = f"{route}/{field}[{pos}]"
                if isinstance(node, (*FUNCTION, ast.ClassDef)):
                    qual = f"{context}.{node.name}" if context else node.name
                    symbol = ""
                    if isinstance(node, FUNCTION):
                        symbol = f"{path}::{qual}"
                        if symbol in self.functions:
                            raise ValueError("Ambiguous function definition")
                        self.functions[symbol] = {
                            "path": path,
                            "name": node.name,
                            "qualname": qual,
                            "line": node.lineno,
                            "first": min([node.lineno, *(d.lineno for d in node.decorator_list)]),
                            "end": node.end_lineno,
                        }
                    self._walk(path, node, qual, symbol, "")
                    continue
                if not owner:
                    if isinstance(node, (ast.stmt, ast.ExceptHandler)):
                        self._walk(path, node, context, owner, location)
                    continue
                if isinstance(node, ast.stmt):
                    role = _role(node)
                    if role is not None:
                        following = children[pos + 1] if pos + 1 < len(children) else None
                        if not (
                            isinstance(node, SIMPLE)
                            and isinstance(following, SIMPLE)
                            and _role(following) is not None
                            and node.end_lineno < following.lineno
                            and node.col_offset == following.col_offset
                        ):
                            following = None
                        self._add(path, owner, node, role, following, location)
                if isinstance(node, (ast.stmt, ast.ExceptHandler, ast.match_case)):
                    self._walk(path, node, context, owner, location)

    def _add(self, path, owner, node, role, following, location):
        base = f"{self.functions[owner]['qualname']}.{_label(node)}"
        self._seen[base] += 1
        tag = base if self._seen[base] == 1 else f"{base}~{self._seen[base]}"
        source = segment(
            self.files[path], getattr(node, role) if role in {"test", "iter"} else node
        )
        signature = fingerprint(owner, location, type(node).__name__, role)
        self.index[tag] = Site(
            tag, owner, path, node, role, following, signature, source, self._snapshots[path]
        )
        self.lines[path].setdefault(node.lineno, []).append(tag)

    def resolve(self, locator: dict) -> Site:
        """Bind the symbol, AST field path and exact source, even for identical siblings."""
        matches = [site for site in self.index.values() if site.locator() == locator]
        if len(matches) != 1:
            raise ValueError("Stale, missing or ambiguous AST anchor")
        return matches[0]

    def display(self) -> str:
        sections = []
        for path, text in self.files.items():
            rows = [f"# {path}"]
            for i, line in enumerate(text.splitlines(), 1):
                tags = self.lines[path].get(i, ())
                rows.append(f"{i} {' '.join(tags)} |{line}")
            sections.append("\n".join(rows))
        return "\n\n".join(sections)
