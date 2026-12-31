"""One JSON answer -> one atomic, source-preserving, symbol-scoped patch."""

from __future__ import annotations

import ast
import json
import re
import textwrap
from dataclasses import dataclass

from backend.harness_v4.edits import Blocked, _unfence, _unique, sha
from backend.sandbox.patch import PatchError, _parse, _rewrite, make_diff

from .scope import guard_fragment, validate
from .symbols import Site, Symbols, segment, span


def _key(node: ast.AST) -> tuple:
    return type(node), node.lineno, node.col_offset, node.end_lineno, node.end_col_offset


def _size(item) -> int:
    if isinstance(item, list):
        return sum(map(_size, item))
    if isinstance(item, ast.AST):
        return sum(not isinstance(n, ast.expr_context) for n in ast.walk(item))
    return 0


def distance(a, b) -> int:
    """Count structurally changed AST nodes without locations, formatting or context."""
    if type(a) is not type(b):
        return max(1, _size(a), _size(b))
    if isinstance(a, list):
        return (
            sum(distance(i, j) for i, j in zip(a, b, strict=False))
            + _size(a[len(b) :])
            + _size(b[len(a) :])
        )
    if not isinstance(a, ast.AST):
        return int(a != b)
    delta, own = 0, False
    for field, left in ast.iter_fields(a):
        right = getattr(b, field, None)
        if isinstance(left, (list, ast.AST)) or isinstance(right, (list, ast.AST)):
            delta += distance(left, right)
        elif type(left) is not type(right) or left != right:
            own = True
    return delta + int(own)


@dataclass
class _Splice:
    old: ast.AST
    new: ast.AST | list[ast.stmt]
    text: str


class _Rewrite(ast.NodeTransformer):
    """Build a separate expected tree. Reject any collateral change in the rendered file."""

    def __init__(self, pieces: list[_Splice]):
        self.changes = {_key(p.old): p.new for p in pieces}
        if len(self.changes) != len(pieces):
            raise Blocked("overlap", "A site may be edited only once")

    def visit(self, node):
        if isinstance(node, (ast.expr, ast.stmt)) and _key(node) in self.changes:
            return self.changes.pop(_key(node))
        return super().visit(node)


def _header(site: Site, code: str, flags: list[str]) -> ast.expr:
    if code.endswith(":"):
        value = code[2:] if code.startswith("elif ") else code
        header = ast.parse(value + " pass").body
        if len(header) != 1 or type(header[0]) is not type(site.node):
            raise Blocked("scope", "Only replace the original condition or iterable")
        if site.field == "iter" and distance(header[0].target, site.node.target):
            raise Blocked("scope", "Keep the original loop target")
        flags.append("remove_header")
        return getattr(header[0], site.field)
    return ast.parse(code, mode="eval").body


def _same_shell(a, b) -> bool:
    if type(a) is not type(b):
        return False
    return all(
        distance(value, getattr(b, k, None)) == 0 for k, value in ast.iter_fields(a) if k != "value"
    )


def _expression(site: Site, expr: ast.expr) -> _Splice:
    guard_fragment(expr)
    text = ast.unparse(expr)
    if isinstance(expr, (ast.Lambda, ast.Yield, ast.YieldFrom, ast.NamedExpr)):
        text = f"({text})"
    return _Splice(site.target, expr, text)


def _compile_edit(site: Site, text: str, code: str, flags: list[str]):
    stmt = site.node
    if code == "SWAP_NEXT":
        other = site.sibling
        if not other:
            raise Blocked("scope", "Swap only adjacent simple statements in a single block")
        a, b = span(text, stmt)
        c, d = span(text, other)
        raw = text.encode()
        if (
            not re.fullmatch(rb"\n[ \t]*", raw[b:c])
            or raw[d:].split(b"\n", 1)[0].strip()
            or raw[:a].rsplit(b"\n", 1)[-1].strip()
        ):
            raise Blocked("scope", "Swap requires two isolated statements without comments")
        return "swap_order", [
            _Splice(stmt, other, segment(text, other)),
            _Splice(other, stmt, segment(text, stmt)),
        ]
    if site.field in {"test", "iter"}:
        expr = _header(site, code, flags)
        op = "guard_condition" if site.field == "test" else "replace_expr"
        return op, [_expression(site, expr)]
    tree = ast.parse(code)
    if not tree.body:
        raise Blocked("shape", "No replacement statement")
    if site.field == "value" and len(tree.body) == 1:
        new = tree.body[0]
        if isinstance(new, ast.Expr) and not isinstance(new.value, (ast.Yield, ast.YieldFrom)):
            return "replace_expr", [_expression(site, new.value)]
        if _same_shell(stmt, new) and new.value is not None:
            flags.append("narrow_value")
            return "replace_expr", [_expression(site, new.value)]
    guard_fragment(tree)
    if len(tree.body) > 3:
        raise Blocked("size", "At most three statements per site")
    if isinstance(stmt, ast.Return) and not any(isinstance(n, ast.Return) for n in ast.walk(tree)):
        raise Blocked("scope", "An edited return site must still return a value")
    # The host writes the indentation, including a possible short conditional.
    before = text.encode()[: span(text, stmt)[0]].rsplit(b"\n", 1)[-1].decode()
    rendered = ast.unparse(tree)
    if "\n" in rendered and (before.strip() or "\t" in before):
        raise Blocked("scope", "Multiline replacement requires an isolated statement")
    return "update_stmt", [_Splice(stmt, tree.body, rendered.replace("\n", "\n" + before))]


def _render(text: str, pieces: list[_Splice]) -> str:
    expected = _Rewrite(pieces)
    target = expected.visit(ast.parse(text))
    if expected.changes:
        raise Blocked("anchor", "Original symbol no longer resolves")
    blob, limit = text.encode(), len(text.encode())
    for p in sorted(pieces, key=lambda s: span(text, s.old), reverse=True):
        a, b = span(text, p.old)
        if b > limit:
            raise Blocked("overlap", "Cannot replace overlapping AST nodes")
        if blob[a:b].decode() != segment(text, p.old):
            raise Blocked("anchor", "Source changed during rewrite")
        blob = blob[:a] + p.text.encode() + blob[b:]
        limit = a
    after = blob.decode()
    if ast.dump(ast.parse(after)) != ast.dump(target):
        raise Blocked("scope", "Rendered syntax would change a neighboring node")
    validate(text, after)
    return after


def decode(raw: str, flags: list[str]) -> dict:
    if not isinstance(raw, str) or len(raw.encode()) > 32_768:
        raise Blocked("shape", "Expected a bounded JSON response")
    obj = json.loads(_unfence(raw, flags, "outer_fence"), object_pairs_hook=_unique)
    if (
        not isinstance(obj, dict)
        or set(obj) != {"change", "edits"}
        or not isinstance(obj["change"], str)
        or not isinstance(obj["edits"], list)
        or not 1 <= len(obj["edits"]) <= 2
    ):
        raise Blocked("shape", "Give one change with one or two symbolic edits")
    for edit in obj["edits"]:
        if (
            not isinstance(edit, dict)
            or set(edit) != {"site", "code"}
            or not all(isinstance(v, str) and v.strip() for v in edit.values())
        ):
            raise Blocked("shape", "Each edit needs a site and nonempty code string")
        if len(edit["code"].encode()) > 1024 or len(edit["code"].splitlines()) > 8:
            raise Blocked("size", "Use a short expression or statement")
    json.dumps(obj, ensure_ascii=False).encode()
    return obj


def outputs_for(files: dict[str, str], diff: str) -> dict[str, str]:
    """Dry-run the frozen sandbox's exact context rules in memory."""
    parsed = _parse(diff)
    if not set(parsed) <= files.keys():
        raise PatchError("Patch points outside the source snapshot")
    return {
        path: _rewrite(path, files[path].encode(), hunks).after.decode()
        for path, hunks in parsed.items()
    }


def translate(raw: str, files: dict[str, str]) -> dict:
    """Pure conversion on a sealed source snapshot. Never import or run candidate code."""
    symbols = Symbols(files)
    flags, edits = [], []
    result = {
        "change": "",
        "decoded": False,
        "cleaning": flags,
        "edits": edits,
        "reason": "",
        "detail": "",
        "cost": 0,
        "diff": "",
        "sha256": "",
    }
    try:
        reply = decode(raw, flags)
        result.update(change=reply["change"], decoded=True)
        by_file: dict[str, list[_Splice]] = {}
        for edit in reply["edits"]:
            tag = edit["site"]
            if tag not in symbols.index:
                raise Blocked("anchor", "Select a symbolic tag exactly as printed")
            anchor = symbols.index[tag].locator()
            site = symbols.resolve(anchor)
            text = files[site.path]
            code = textwrap.dedent(_unfence(edit["code"], flags, "code_fence")).strip()
            op, pieces = _compile_edit(site, text, code, flags)
            changes = []
            for p in pieces:
                cost = (
                    distance([p.old], p.new) if isinstance(p.new, list) else distance(p.old, p.new)
                )
                if not cost:
                    raise Blocked("unchanged", "This replacement leaves the AST unchanged")
                changes.append(
                    {
                        "line": p.old.lineno,
                        "end": p.old.end_lineno,
                        "old": segment(text, p.old),
                        "new": p.text,
                        "nodes": cost,
                    }
                )
            edits.append({**anchor, "op": op, "pieces": changes})
            by_file.setdefault(site.path, []).extend(pieces)
        diffs, rendered = [], {}
        for path, pieces in sorted(by_file.items()):
            after = _render(files[path], pieces)
            rendered[path] = after
            diffs.append(make_diff(path, files[path], after))
        merged = {**files, **rendered}
        if (
            sum(map(len, merged.values())) > 12_000
            or sum(len(t.splitlines()) for t in merged.values()) > 240
        ):
            raise Blocked("size", "Patch exceeds the production snapshot budget")
        diff = "".join(diffs)
        if outputs_for(files, diff) != rendered:
            raise Blocked("anchor", "Sandbox reconstruction differs from the AST edit")
        cost = sum(c["nodes"] for edit in edits for c in edit["pieces"])
        result.update(diff=diff, sha256=sha(diff), cost=cost)
    except Blocked as exc:
        result.update(reason=exc.reason, detail=str(exc)[:180])
    except SyntaxError as exc:
        result.update(reason="syntax", detail=exc.msg[:160])
    except PatchError as exc:
        result.update(reason="anchor", detail=str(exc)[:160])
    except (ValueError, TypeError, OverflowError, RecursionError) as exc:
        result.update(reason="shape", detail=type(exc).__name__)
    return result
