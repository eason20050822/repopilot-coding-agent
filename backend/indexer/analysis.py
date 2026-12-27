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
    elements: dict[str, str] = field(default_factory=dict)
    receivers: set[str] = field(default_factory=set)

    def bind(self, name: str, target: str, element: str = "", *, instance: bool = False) -> None:
        self.bindings[name] = target
        if instance:
            self.receivers.add(name)
        else:
            self.receivers.discard(name)
        if element:
            self.elements[name] = element
        else:
            self.elements.pop(name, None)

    def binding_scope(self, name: str) -> Scope | None:
        scope: Scope | None = self
        while scope and name not in scope.bindings:
            scope = scope.parent
        return scope

    def lookup(self, name: str) -> str:
        head, dot, tail = name.partition(".")
        scope = self.binding_scope(head)
        target = scope.bindings[head] if scope else ""
        return target + dot + tail if target else ""

    def element_of(self, expression: ast.expr) -> str:
        if isinstance(expression, ast.Name):
            scope = self.binding_scope(expression.id)
            if scope:
                return scope.elements.get(expression.id, "")
        return ""


@dataclass(slots=True)
class Site:
    scope: Scope
    spelling: str
    kind: RefKind
    line: int
    column: int
    # None defers resolution until all modules have been read. An empty string
    # means an explicitly shadowed local with no statically known type.
    target: str | None = None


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


_BUILTINS = {"list", "tuple", "set", "frozenset"}
_TYPING = {
    "List",
    "Tuple",
    "Set",
    "FrozenSet",
    "Sequence",
    "MutableSequence",
    "Iterable",
    "Collection",
    "Iterator",
    "AsyncIterable",
    "AsyncIterator",
    "AbstractSet",
    "MutableSet",
}


def _annotation(node: ast.expr) -> ast.expr:
    """Parse a quoted forward reference without evaluating code."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) <= 2048:
        try:
            return ast.parse(node.value, mode="eval").body
        except (SyntaxError, ValueError, RecursionError):
            pass
    return node


def _named_type(node: ast.expr, scope: Scope) -> str:
    node = _annotation(node)
    head = node
    while isinstance(head, ast.Attribute):
        head = head.value
    # A computed annotation such as factory().Item is not a static class name.
    return scope.lookup(_dotted(node)) if isinstance(head, ast.Name) else ""


def _typed_binding(node: ast.expr, scope: Scope) -> tuple[str, str]:
    """Track only homogeneous, explicitly annotated containers.

    A dictionary iterates over keys. A union or heterogeneous tuple may yield
    objects of different classes. None of those proves a unique receiver.
    """
    node = _annotation(node)
    if not isinstance(node, ast.Subscript):
        return _named_type(node, scope), ""
    if not isinstance(node.value, (ast.Name, ast.Attribute)):
        return "", ""
    base = _dotted(node.value)
    resolved = scope.lookup(base)
    module, _, name = resolved.rpartition(".")
    if base in _BUILTINS and scope.binding_scope(base) is None:
        name = base
    elif module not in {"typing", "collections.abc"} or name not in _TYPING:
        return "", ""
    value = node.slice
    if name in {"tuple", "Tuple"} and isinstance(value, ast.Tuple):
        if len(value.elts) != 2 or not (
            isinstance(value.elts[1], ast.Constant) and value.elts[1].value is Ellipsis
        ):
            return "", ""
        value = value.elts[0]
    return "", _named_type(value, scope)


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

    def __init__(self, path: str, source: str, *, version: str = "v1", node_limit: int = 100_000):
        self.path = path
        self.typed = version in {"v2", "v3"}
        self.track_fields = version == "v3"
        self.field_types: dict[str, set[str]] = {}
        self.name = module_name(path)
        self.package = self.name if path.endswith("/__init__.py") else self.name.rpartition(".")[0]
        self.scope = Scope()
        self.definitions: dict[str, Symbol] = {}
        self.symbols: list[Symbol] = []
        self.sites: list[Site] = []
        self.imports: list[tuple[str, str, int]] = []
        self._lines = source.split("\n")
        tree = ast.parse(source, filename=path)
        self.node_count = 0
        for _ in ast.walk(tree):
            self.node_count += 1
            if self.node_count > node_limit:
                raise IndexLimitError("AST node budget exceeded")
        if self.typed:
            # Quoted or postponed annotations can name classes declared later.
            for statement in tree.body:
                if isinstance(statement, ast.ClassDef):
                    self.scope.bind(statement.name, _join(self.name, statement.name))
        self.visit(tree)
        self._lines = []

    def _site(self, node: ast.AST, name: str, kind: RefKind, target: str | None = None) -> None:
        # AST offsets count UTF-8 bytes. Editors expect one-based character offsets.
        line, offset = node.lineno, node.col_offset
        text = self._lines[line - 1]
        column = offset + 1 if text.isascii() else len(text.encode()[:offset].decode()) + 1
        if self.typed and target is None:
            # A subsequent assignment must not retroactively change a loop
            # variable's type. Globals can still be resolved after import.
            bound = self.scope.binding_scope(name.partition(".")[0])
            if kind == "call" and bound is not None and name in bound.receivers:
                # x() on an instance is not a constructor call. __call__ may
                # be dynamically supplied, so only resolve explicit methods.
                target = ""
            elif bound is not None and (bound.owner is not None or bound is self.scope):
                target = self.scope.lookup(name)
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
        self.scope.bind(node.name, absolute)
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
                    if self.typed and arg.annotation:
                        direct, element = _typed_binding(arg.annotation, previous)
                        if arg is args.vararg:
                            local.bind(arg.arg, "", direct)
                        elif arg is args.kwarg:
                            local.bind(arg.arg, "")
                        else:
                            local.bind(arg.arg, direct, element, instance=bool(direct))
                    else:
                        local.bind(
                            arg.arg,
                            previous.lookup(_dotted(arg.annotation)) if arg.annotation else "",
                        )
            if in_class and parent:
                for receiver in ("self", "cls"):
                    if receiver in local.bindings:
                        local.bind(
                            receiver, _join(self.name, parent.qualname), instance=receiver == "self"
                        )

        self.scope = local
        for statement in node.body:
            self.visit(statement)
        self.scope = previous

    visit_ClassDef = visit_FunctionDef = visit_AsyncFunctionDef = _definition

    def visit_Import(self, node: ast.Import) -> None:
        for item in node.names:
            head = item.name.split(".")[0]
            self.scope.bind(item.asname or head, item.name if item.asname else head)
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
                self.scope.bind(name, target)
                self._site(item, name, "import", target)

    def _remember_field(
        self, target: ast.expr, value: ast.expr | None, annotation: ast.expr | None = None
    ) -> None:
        if not self.track_fields or not isinstance(target, ast.Attribute):
            return
        if not isinstance(target.value, ast.Name) or target.value.id != "self":
            return
        owner = self.scope.lookup("self")
        if not owner:
            return
        candidates = self.field_types.setdefault(_join(owner, target.attr), set())
        if annotation is not None:
            candidates.add(_named_type(annotation, self.scope))
        if isinstance(value, ast.Call):
            ctor = value.func.value if isinstance(value.func, ast.Subscript) else value.func
            candidates.add(self.scope.lookup(_dotted(ctor)))
        elif isinstance(value, ast.Name):
            candidates.add(self.scope.lookup(value.id))
        elif value is not None:
            candidates.add("")

    def visit_Assign(self, node: ast.Assign) -> None:
        # Infer the receiver in 'client = Client()' and simple local aliases.
        self.visit(node.value)
        for target in node.targets:
            self._remember_field(target, node.value)
            if isinstance(target, ast.Name):
                src = (
                    self.scope.binding_scope(node.value.id)
                    if isinstance(node.value, ast.Name)
                    else None
                )
                instance = isinstance(node.value, ast.Call) or bool(
                    src and isinstance(node.value, ast.Name) and node.value.id in src.receivers
                )
                self.scope.bind(
                    target.id,
                    self.scope.lookup(_dotted(node.value)),
                    self.scope.element_of(node.value),
                    instance=instance,
                )
            elif self.typed:
                self._bind_target(target, "")
            self.visit(target)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if not self.typed:
            return self.generic_visit(node)
        if node.value:
            self.visit(node.value)
        self.visit(node.annotation)
        self._remember_field(node.target, node.value, node.annotation)
        if isinstance(node.target, ast.Name):
            direct, element = _typed_binding(node.annotation, self.scope)
            self.scope.bind(node.target.id, direct, element, instance=bool(direct))
        self.visit(node.target)

    def _bind_target(self, target: ast.expr, receiver: str) -> None:
        if isinstance(target, ast.Name):
            self.scope.bind(target.id, receiver, instance=bool(receiver))
        elif isinstance(target, (ast.List, ast.Tuple)):
            for child in target.elts:
                self._bind_target(child, "")
        elif isinstance(target, ast.Starred):
            self._bind_target(target.value, "")

    def visit_For(self, node: ast.For | ast.AsyncFor) -> None:
        if not self.typed:
            return self.generic_visit(node)
        self.visit(node.iter)
        outer = self.scope
        self.scope = Scope(outer.owner, outer)
        self._bind_target(node.target, outer.element_of(node.iter))
        self.visit(node.target)
        for statement in node.body:
            self.visit(statement)
        # A loop may not run. Invalidate changed names, including aliases of
        # the target, without leaking the inferred type outside the body.
        for changed in self.scope.bindings:
            outer.bind(changed, "")
        self.scope = outer
        for statement in node.orelse:
            self.visit(statement)

    visit_AsyncFor = visit_For

    def _comprehension(
        self, node: ast.GeneratorExp | ast.ListComp | ast.SetComp | ast.DictComp
    ) -> None:
        if not self.typed:
            return self.generic_visit(node)
        outer = self.scope
        # Python evaluates each iterator before binding its target. The
        # expression is visited last, inside the comprehension's own scope.
        for position, gen in enumerate(node.generators):
            self.visit(gen.iter)
            receiver = self.scope.element_of(gen.iter)
            if position == 0:
                self.scope = Scope(outer.owner, outer)
            self._bind_target(gen.target, receiver)
            self.visit(gen.target)
            for condition in gen.ifs:
                self.visit(condition)
        if isinstance(node, ast.DictComp):
            self.visit(node.key)
            self.visit(node.value)
        else:
            self.visit(node.elt)
        self.scope = outer

    visit_GeneratorExp = visit_ListComp = visit_SetComp = visit_DictComp = _comprehension

    def visit_Lambda(self, node: ast.Lambda) -> None:
        if not self.typed:
            return self.generic_visit(node)
        args = node.args
        self.visit(args)
        outer = self.scope
        self.scope = Scope(outer.owner, outer)
        for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]:
            if arg is not None:
                self.scope.bind(arg.arg, "")
        self.visit(node.body)
        self.scope = outer

    def visit_Call(self, node: ast.Call) -> None:
        name = "" if self.typed and isinstance(node.func, ast.Call) else _dotted(node.func)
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


class IndexLimitError(ValueError):
    """A source file exceeded a static-analysis resource limit."""


def _resolve_export(name: str, exports: dict[str, str], typed: bool) -> str:
    """Follow both direct reexports and, in v2, reexported class receivers."""
    seen = set()
    while name:
        prefix = name
        if typed:
            while prefix and prefix not in exports:
                prefix = prefix.rpartition(".")[0]
        if prefix not in exports or prefix in seen:
            break
        seen.add(prefix)
        name = exports[prefix] + name[len(prefix) :]
        if typed and (len(seen) >= 32 or len(name) > 8192):
            return ""
    return name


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
    receivers = {}
    for module in modules:
        for field_name, candidates in module.field_types.items():
            if len(candidates) != 1:
                continue
            resolved = _resolve_export(next(iter(candidates)), exports, True)
            if resolved in symbols and symbols[resolved].kind == "class":
                receivers[field_name] = resolved
    references = []
    for module in modules:
        for candidate, fallback, line in module.imports:
            target_path = paths.get(candidate) or (paths.get(fallback) if fallback else None)
            if target_path and target_path != module.path:
                imports.add(Edge(module.path, target_path, line))
        for site in module.sites:
            name = site.target if site.target is not None else site.scope.lookup(site.spelling)
            name = _resolve_export(name, exports, module.typed)
            if module.track_fields and site.kind == "call":
                owner, _, method = name.rpartition(".")
                if owner in receivers:
                    name = _join(receivers[owner], method)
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
