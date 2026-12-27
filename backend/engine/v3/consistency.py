"""Repair disagreements between methods that maintain the same data structure."""

from __future__ import annotations

import ast
from collections import defaultdict
from collections.abc import Iterator

from .mappings import Access, accesses
from .model import Change, Plan, Scope, one, reads


def _extend(s: Scope, keys: list[Access]) -> Iterator[Plan]:
    """A memoized computation uses more request parameters than its lookup key."""
    if not (any(k.mode == "store" for k in keys) and any(k.mode == "read" for k in keys)):
        return
    if not all(isinstance(k.key, ast.Name) for k in keys):
        return
    names = {k.key.id for k in keys}
    if len(names) != 1:
        return
    name = next(iter(names))
    params = [*s.params[1:], *(arg.arg for arg in s.fn.args.kwonlyargs)]
    if name not in params:
        return
    for op in keys:
        if op.mode != "store":
            continue
        rhs = next((v for _, t, v in s.bindings if t is op.site), None)
        if isinstance(rhs, ast.Name):
            rhs = s.defined.get(rhs.id)
        if not isinstance(rhs, (ast.Call, ast.Await, ast.BinOp)) or not reads(rhs, name):
            continue
        extra = [p for p in params if p != name and reads(rhs, p)]
        if not 1 <= len(extra) <= 3:
            continue
        projection = f"({', '.join([name, *extra])})"
        yield Plan(
            "parameter-projection",
            "缓存写入依赖多个实参，统一扩展命中检查、读写和移除键。",
            26,
            tuple(Change(k.key, projection) for k in keys),
        )
        break


def _evict(
    s: Scope, source: str, cache: str, keys: list[Access], intent: set[str]
) -> Iterator[Plan]:
    if cache in {op.owner for op in accesses(s.nodes)}:
        return
    for op in keys:
        if op.mode not in {"store", "remove"} or not isinstance(op.key, ast.Name):
            continue
        stmt = next((p for p in s.unit.ancestors(op.site) if isinstance(p, ast.stmt)), None)
        if not isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.Delete, ast.Expr, ast.AugAssign)):
            continue
        action = f"self.{cache}.pop({op.key.id}, None)"
        new = ast.unparse(stmt) + "\n" + action
        yield one(
            "invalidate-projection",
            f"只在 {source} 更新成功后移除依赖表 {cache} 的同键条目。",
            27 if "stale" in intent else 13,
            stmt,
            new,
        )


def consistency(s: Scope, intent: set[str]) -> Iterator[Plan]:
    if s.receiver != "self" or s.fn.name == "__init__":
        return
    groups = defaultdict(list)
    for op in accesses(s.nodes):
        groups[op.owner].append(op)
    for owner, keys in groups.items():
        yield from _extend(s, keys)
        for fact in s.facts:
            if len(fact) < 3 or fact[1] != owner:
                continue
            if fact[0] == "dependent":
                yield from _evict(s, owner, fact[2], keys, intent)
            if fact[0] == "key-function":
                for binding, left, value in s.bindings:
                    if not (
                        isinstance(left, ast.Name)
                        and isinstance(value, ast.Call)
                        and len(value.args) == 1
                        and not value.keywords
                        and ast.unparse(value.func) == fact[2]
                        and isinstance(value.args[0], ast.Name)
                    ):
                        continue
                    changed = tuple(
                        Change(op.key, left.id)
                        for op in keys
                        if op.key.lineno > binding.lineno
                        and isinstance(op.key, ast.Name)
                        and op.key.id == value.args[0].id
                        and left.id != op.key.id
                    )
                    if changed:
                        yield Plan(
                            "reuse-key",
                            "同一映射的其他访问点使用同一转换，复用当前作用域已计算的结果。",
                            26,
                            changed,
                        )
            if fact[0] == "key-transform":
                suffix = "".join(f".{method}()" for method in fact[2:])
                edits = tuple(
                    Change(op.key, op.key.id + suffix)
                    for op in keys
                    if isinstance(op.key, ast.Name)
                    and op.key.id in s.params
                    and op.key.id not in s.defined
                )
                if edits:
                    yield Plan(
                        "key-agreement",
                        "复用同一映射其他访问点一致采用的字符串规范化步骤。",
                        24,
                        edits,
                    )
