"""Collect lexical bindings first, then link call sites across Python modules.

No repository code is imported. A call edge means that the lexical name can
be resolved to a definition. Dynamic dispatch and star imports are not guessed.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from typing import Literal

Definition = ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
RefKind = Literal["definition", "import", "call", "read", "write"]


@dataclass(frozen=True, slots=True)
class Symbol:
    id: str
    path: str
    name: str
    qualname: str
    start: int
    end: int
    kind: str
    signature: str


@dataclass(frozen=True, order=True, slots=True)
class Edge:
    source: str
    target: str
    line: int


@dataclass(slots=True)
class Scope:
    owner: Symbol | None = None
    parent: Scope | None = None
    bindings: dict[str, str] = field(default_factory=dict)

    def lookup(self, name: str) -> str:
        head, dot, tail = name.partition(".")
        scope: Scope | None = self
        while scope:
            if head in scope.bindings:
                target = scope.bindings[head]
                return target + dot + tail if target else ""
            scope = scope.parent
        return ""


@dataclass(slots=True)
class Site:
    scope: Scope
    spelling: str
    kind: RefKind
    line: int
    column: int
    # Definitions and imports know their qualified name at declaration time.
    target: str = ""


def module_name(path: str) -> str:
    path = path.removeprefix("src/").removesuffix(".py")
    return "" if path == "__init__" else path.removesuffix("/__init__").replace("/", ".")


def _join(prefix: str, name: str) -> str:
    return f"{prefix}.{name}" if prefix else name


def _dotted(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return _join(base, node.attr) if base else ""
    if isinstance(node, ast.Call):  # e.g. Service().refresh()
        return _dotted(node.func)
    return ""


def _signature(node: Definition) -> str:
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(base) for base in node.bases)
        text = "class " + node.name + (f"({bases})" if bases else "")
    else:
        prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
        text = f"{prefix}def {node.name}({ast.unparse(node.args)})"
        if node.returns:
            text += " -> " + ast.unparse(node.returns)
    return text if len(text) <= 240 else text[:239] + "…"


class Module(ast.NodeVisitor):
    """Record scopes, aliases, and unresolved uses in a single AST walk."""

    def __init__(self, path: str, source: str):
        self.path = path
        self.name = module_name(path)
        self.package = self.name if path.endswith("/__init__.py") else self.name.rpartition(".")[0]
        self.scope = Scope()
        self.definitions: dict[str, Symbol] = {}
        self.symbols: list[Symbol] = []
        self.sites: list[Site] = []
        self.imports: list[tuple[str, str, int]] = []
        self._lines = source.split("\n")
        self.visit(ast.parse(source, filename=path))
        self._lines = []

    def _site(self, node: ast.AST, name: str, kind: RefKind, target: str = "") -> None:
        # AST offsets count UTF-8 bytes. Editors expect one-based character offsets.
        line, offset = node.lineno, node.col_offset
        text = self._lines[line - 1]
        column = offset + 1 if text.isascii() else len(text.encode()[:offset].decode()) + 1
        self.sites.append(Site(self.scope, name, kind, line, column, target))

    def _definition(self, node: Definition) -> None:
        parent = self.scope.owner
        qual = _join(parent.qualname, node.name) if parent else node.name
        absolute = _join(self.name, qual)
        kind = "method" if parent and parent.kind == "class" else "function"
        if isinstance(node, ast.ClassDef):
            kind = "class"
        elif isinstance(node, ast.AsyncFunctionDef):
            kind = "async_" + kind
        uid = f"{self.path}:{qual}"
        if absolute in self.definitions:
            uid += f"@{node.lineno}"
        symbol = Symbol(
            uid,
            self.path,
            node.name,
            qual,
            node.lineno,
            node.end_lineno or node.lineno,
            kind,
            _signature(node),
        )
        self.symbols.append(symbol)
        self.definitions[absolute] = symbol
        self.scope.bindings[node.name] = absolute
        self._site(node, node.name, "definition", uid)

        for decorator in node.decorator_list:
            self.visit(decorator)
        previous = self.scope
        # Method bodies cannot access class attributes by unqualified name.
        in_class = parent is not None and parent.kind == "class"
        lexical_parent = previous.parent if in_class else previous
        local = Scope(symbol, lexical_parent)
        if isinstance(node, ast.ClassDef):
            for base in node.bases:
                self.visit(base)
        else:
            args = node.args
            self.visit(args)
            if node.returns:
                self.visit(node.returns)
            for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]:
                if arg is not None:
                    local.bindings[arg.arg] = (
                        previous.lookup(_dotted(arg.annotation)) if arg.annotation else ""
                    )
            if in_class and parent:
                for receiver in ("self", "cls"):
                    if receiver in local.bindings:
                        local.bindings[receiver] = _join(self.name, parent.qualname)

        self.scope = local
        for statement in node.body:
            self.visit(statement)
        self.scope = previous

    visit_ClassDef = visit_FunctionDef = visit_AsyncFunctionDef = _definition

    def visit_Import(self, node: ast.Import) -> None:
        for item in node.names:
            head = item.name.split(".")[0]
            self.scope.bindings[item.asname or head] = item.name if item.asname else head
            self.imports.append((item.name, "", node.lineno))
            self._site(item, item.asname or item.name, "import", item.name)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        base = node.module or ""
        if node.level:
            parts = self.package.split(".")
            keep = len(parts) - node.level + 1
            if keep < 0:
                return
            base = ".".join([*parts[:keep], base]).strip(".")
        for item in node.names:
            target = _join(base, item.name)
            self.imports.append((target, base, node.lineno))
            if item.name != "*":
                name = item.asname or item.name
                self.scope.bindings[name] = target
                self._site(item, name, "import", target)

    def visit_Assign(self, node: ast.Assign) -> None:
        # Infer the receiver in 'client = Client()' and simple local aliases.
        self.visit(node.value)
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.scope.bindings[target.id] = self.scope.lookup(_dotted(node.value))
            self.visit(target)

    def visit_Call(self, node: ast.Call) -> None:
        name = _dotted(node.func)
        if name:
            self._site(node.func, name, "call")
            if isinstance(node.func, ast.Attribute):
                self.visit(node.func.value)
        else:
            self.visit(node.func)
        for arg in [*node.args, *node.keywords]:
            self.visit(arg)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if name := _dotted(node):
            self._site(node, name, "read" if isinstance(node.ctx, ast.Load) else "write")
        self.visit(node.value)

    def visit_Name(self, node: ast.Name) -> None:
        self._site(node, node.id, "read" if isinstance(node.ctx, ast.Load) else "write")


def link(modules: list[Module]) -> tuple[list[Edge], list[Edge], list[tuple[str, dict]]]:
    paths = {module.name: module.path for module in modules}
    symbols = {key: value for module in modules for key, value in module.definitions.items()}
    exports = {
        _join(module.name, name): target
        for module in modules
        for name, target in module.scope.bindings.items()
        if target and target != _join(module.name, name)
    }
    imports: set[Edge] = set()
    calls: set[Edge] = set()
    references = []
    for module in modules:
        for candidate, fallback, line in module.imports:
            target_path = paths.get(candidate) or (paths.get(fallback) if fallback else None)
            if target_path and target_path != module.path:
                imports.add(Edge(module.path, target_path, line))
        for site in module.sites:
            name = site.target or site.scope.lookup(site.spelling)
            # Follow re-exports without looping through a circular import.
            seen: set[str] = set()
            while name in exports and name not in seen:
                seen.add(name)
                name = exports[name]
            symbol = symbols.get(name)
            owner = site.scope.owner
            if site.kind == "call" and symbol and owner:
                calls.add(Edge(owner.id, symbol.id, site.line))
            data = {
                "path": module.path,
                "line": site.line,
                "column": site.column,
                "kind": site.kind,
                "symbol": symbol.id if symbol else (name or site.spelling),
            }
            references.append((site.spelling, data))
    return sorted(imports), sorted(calls), references
