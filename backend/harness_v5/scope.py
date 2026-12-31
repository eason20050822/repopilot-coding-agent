"""Conservative additional scope checks on short, already parsed Python edits."""

from __future__ import annotations

import ast
import builtins
import symtable

from backend.harness_v4.edits import Blocked, _validate

from .symbols import FUNCTION

# New fragments have no need to inspect the caller, files, imports or test machinery.
_BLOCKED = set(
    "sys os io inspect ctypes socket pathlib subprocess builtins importlib gc marshal pickle "
    "pytest unittest requests httpx shutil tempfile runpy traceback linecache multiprocessing "
    "threading pdb input open read write read_text write_text subprocess run_until_complete "
    "settrace setprofile currentframe getframe f_globals f_locals f_back gi_frame cr_frame "
    "globals locals eval exec compile vars getattr setattr delattr help dir breakpoint exit "
    "quit load_module reload popen system execv spawn run_in_executor start_server "
    "open_connection create_subprocess_exec create_subprocess_shell sendfile rmtree "
    "unlink mkdir chmod chdir rename replace_file audit set_event_loop_policy".split()
)
_RESTRICTED = (
    ast.Import,
    ast.ImportFrom,
    ast.Global,
    ast.Nonlocal,
    ast.ClassDef,
    *FUNCTION,
    ast.While,
    ast.AsyncFor,
    ast.For,
    ast.Try,
    ast.With,
    ast.AsyncWith,
    ast.Match,
    ast.NamedExpr,
)


def guard_fragment(node: ast.AST) -> None:
    nodes = list(ast.walk(node))
    if len(nodes) > 144 or sum(isinstance(n, ast.stmt) for n in nodes) > 4:
        raise Blocked("size", "Limit a micro-edit to four short statements")
    for child in nodes:
        if isinstance(child, _RESTRICTED) or type(child).__name__ in {"TryStar", "TypeAlias"}:
            raise Blocked("policy", "No new loops, definitions, imports or nonlocal control")
        if isinstance(child, (ast.Name, ast.Attribute)):
            name = child.id if isinstance(child, ast.Name) else child.attr
            if name.startswith("__") or name in _BLOCKED:
                raise Blocked("policy", f"Unsupported operation {name}")
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            if any(
                mark in child.value.casefold() for mark in ("__builtins__", "__globals__", "://")
            ):
                raise Blocked("policy", "Unsupported reflective or network literal")


def _bindings(target: ast.AST | None) -> set[str]:
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, ast.Starred):
        return _bindings(target.value)
    if isinstance(target, (ast.List, ast.Tuple)):
        return set().union(*(_bindings(e) for e in target.elts))
    return set()


def _reads(node: ast.AST | None) -> set[str]:
    if node is None or isinstance(node, (*FUNCTION, ast.ClassDef)):
        return set()
    if isinstance(node, ast.Lambda):
        # Default arguments still read the surrounding scope at creation time.
        args = node.args
        names = {a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs]}
        names.update(a.arg for a in (args.vararg, args.kwarg) if a)
        return _reads(args) | (_reads(node.body) - names)
    if isinstance(node, ast.Name):
        return {node.id} if isinstance(node.ctx, ast.Load) else set()
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
        # Only names bound by earlier generators are available in the iterable.
        bound, refs = set(), set()
        for g in node.generators:
            refs.update(_reads(g.iter) - bound)
            bound.update(_bindings(g.target))
            for test in g.ifs:
                refs.update(_reads(test) - bound)
        values = [node.key, node.value] if isinstance(node, ast.DictComp) else [node.elt]
        for expr in values:
            refs.update(_reads(expr) - bound)
        return refs
    return set().union(*(_reads(n) for n in ast.iter_child_nodes(node)))


def _early(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """A must-be-defined analysis for simple assignments, guards and loop variables.

    In complex control flow err on the side of fewer claims. This is not a proof
    of name safety. Python's symbol table separately catches missing globals.
    """
    bound = {arg.arg for arg in ast.walk(fn.args) if isinstance(arg, ast.arg)}
    local, outer, misses = set(), set(), set()
    todo = list(fn.body)
    while todo:
        n = todo.pop()
        if isinstance(n, (*FUNCTION, ast.ClassDef)):
            local.add(n.name)
            continue
        if isinstance(n, (ast.Lambda, ast.ListComp, ast.GeneratorExp, ast.SetComp, ast.DictComp)):
            continue
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            outer.update(n.names)
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            local.add(n.id)
        todo.extend(ast.iter_child_nodes(n))
    local -= outer

    def block(stmts, incoming: set[str]):
        live = set(incoming)
        for stmt in stmts:
            if isinstance(stmt, (*FUNCTION, ast.ClassDef)):
                live.add(stmt.name)
                continue
            if isinstance(stmt, ast.If):
                misses.update(_reads(stmt.test) & local - live)
                left = block(stmt.body, live)
                right = block(stmt.orelse, live)
                if left is None and right is None:
                    return None
                live = right if left is None else left if right is None else left & right
                continue
            if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                is_while = isinstance(stmt, ast.While)
                misses.update(_reads(stmt.test if is_while else stmt.iter) & local - live)
                block(stmt.body, live if is_while else live | _bindings(stmt.target))
                block(stmt.orelse, live)
                continue
            if (
                isinstance(stmt, (ast.With, ast.AsyncWith, ast.Try, ast.Match))
                or type(stmt).__name__ == "TryStar"
            ):
                # Do not guess which handler, context manager or match arm will run.
                live.update(
                    n.id
                    for n in ast.walk(stmt)
                    if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
                )
                continue
            reads = _reads(stmt)
            if isinstance(stmt, ast.AugAssign):
                reads |= _bindings(stmt.target)
            misses.update((reads & local) - live)
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    live.update(_bindings(target))
            elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)) and stmt.value:
                live.update(_bindings(stmt.target))
            elif isinstance(stmt, ast.Delete):
                for target in stmt.targets:
                    live.difference_update(_bindings(target))
            elif isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
                return None
        return live

    block(fn.body, bound)
    return misses


def _early_by_scope(source: str) -> set[tuple[int, str]]:
    functions = [n for n in ast.walk(ast.parse(source)) if isinstance(n, FUNCTION)]
    functions.sort(key=lambda n: (n.lineno, n.col_offset))
    return {(i, name) for i, fn in enumerate(functions) for name in _early(fn)}


def _missing_by_scope(source: str) -> set[tuple[tuple, str]]:
    """An existing unresolved reference in a sibling must not mask a new one."""
    module = symtable.symtable(source, "<edit>", "exec")
    known = set(dir(builtins)) | {"__name__", "__file__", "__package__"}
    known.update(s.get_name() for s in module.get_symbols() if s.is_assigned() or s.is_imported())
    pending = [((), module)]
    result = set()
    while pending:
        owners, scope = pending.pop()
        for symbol in scope.get_symbols():
            if symbol.is_global() and symbol.is_referenced() and symbol.get_name() not in known:
                result.add((owners, symbol.get_name()))
        for child in scope.get_children():
            pending.append(((*owners, child.get_name()), child))
    return result


def validate(before: str, after: str) -> None:
    _validate(before, after)
    missing = _early_by_scope(after) - _early_by_scope(before)
    if missing:
        names = ", ".join(sorted({name for _, name in missing}))
        raise Blocked("undefined", f"Local may be used before assignment: {names[:128]}")
    unresolved = _missing_by_scope(after) - _missing_by_scope(before)
    if unresolved:
        names = ", ".join(sorted({name for _, name in unresolved}))
        raise Blocked("undefined", f"Unknown in this scope: {names[:128]}")
