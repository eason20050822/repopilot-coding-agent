"""Turn a bounded line-edit proposal into an exact diff. Never import candidate code."""

from __future__ import annotations

import ast
import builtins
import hashlib
import importlib
import json
import re
import symtable
import textwrap
from collections import Counter
from pathlib import PurePosixPath

from backend.sandbox.collection import production
from backend.sandbox.patch import PatchError, make_diff

_FUNCTIONS = (ast.AsyncFunctionDef, ast.FunctionDef)
_ALLOWED_MODULES = frozenset(
    "asyncio bisect collections collections.abc copy dataclasses datetime decimal enum "
    "fractions functools heapq itertools math operator re statistics string typing unicodedata".split()
)
_UNSAFE = frozenset(
    "eval exec compile globals locals vars __import__ breakpoint open input getattr setattr "
    "delattr exit quit system popen run_in_executor create_subprocess_exec create_subprocess_shell "
    "open_connection start_server start_unix_server connect socket write_text read_text "
    "read_bytes write_bytes unlink mkdir rmdir rename chmod chdir fork spawn kill load_module "
    "import_module exec_module get_event_loop_policy audit exitfunc".split()
)
_FENCE = re.compile(r"\s*```(?:json|python|py)?[ \t]*\r?\n(.*?)\r?\n[ \t]*```\s*", re.S | re.I)


class Blocked(ValueError):
    def __init__(self, reason: str, detail: str):
        self.reason = reason
        super().__init__(detail)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _owners(text: str) -> dict[int, ast.FunctionDef | ast.AsyncFunctionDef]:
    """One-line definitions are not replaceable without touching the header."""
    by_line = {}
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, _FUNCTIONS) and node.body[0].lineno > node.lineno:
            for line in range(node.body[0].lineno, node.end_lineno + 1):
                by_line[line] = node
    return by_line


def inventory(files: dict[str, str]) -> list[dict]:
    if not files or sum(len(s) for s in files.values()) > 12_000:
        raise ValueError("Expected a small production snapshot")
    blocks = []
    first = 1
    for path, text in sorted(files.items()):
        p = PurePosixPath(path)
        if (
            not production(path)
            or p.is_absolute()
            or p.suffix != ".py"
            or p.as_posix() != path
            or ".." in p.parts
            or any(c in path for c in "\\:\n\r")
        ):
            raise ValueError("Invalid production path")
        lines = text.splitlines()
        editable = [first + i - 1 for i in _owners(text) if lines[i - 1].strip()]
        blocks.append({"path": path, "first": first, "lines": lines, "editable": sorted(editable)})
        first += len(lines)
    if first > 241 or not any(f["editable"] for f in blocks):
        raise ValueError("Expected at most 240 lines with an editable function")
    return blocks


def _unique(items: list[tuple]) -> dict:
    result = dict(items)
    if len(result) != len(items):
        raise Blocked("shape", "Duplicate JSON field")
    return result


def _unfence(raw: str, flags: list, label: str) -> str:
    hit = _FENCE.fullmatch(raw)
    if hit:
        flags.append(label)
        return hit[1]
    return raw


def _decode(raw: str, flags: list) -> dict:
    if len(raw.encode()) > 32_768:
        raise Blocked("shape", "Response too large")
    data = json.loads(_unfence(raw, flags, "outer_fence"), object_pairs_hook=_unique)
    if (
        not isinstance(data, dict)
        or set(data) != {"change", "edits"}
        or not isinstance(data["change"], str)
        or not isinstance(data["edits"], list)
        or not 1 <= len(data["edits"]) <= 2
    ):
        raise Blocked("shape", "Expected a change summary and 1-2 edits")
    for item in data["edits"]:
        if (
            not isinstance(item, dict)
            or set(item) != {"start", "end", "new_lines"}
            or type(item["start"]) is not int
            or type(item["end"]) is not int
            or not isinstance(item["new_lines"], list)
            or not all(isinstance(line, str) for line in item["new_lines"])
        ):
            raise Blocked("shape", "An edit needs integer start/end and a list of strings")
    return data


def _body(lines: list[str], owner, old: list[str], flags: list) -> list[str]:
    if any("\0" in s for s in lines):
        raise Blocked("shape", "Embedded null byte")
    if any("\n" in s or "\r" in s for s in lines):
        flags.append("split_lines")
    text = _unfence("\n".join(lines).replace("\r\n", "\n"), flags, "code_fence")
    rows = text.strip("\n").splitlines()
    if not rows:
        return []
    if all(not s.strip() or re.match(r"^\s*\d+\|", s) for s in rows):
        rows = [re.sub(r"^\s*\d+\|", "", s) for s in rows]
        flags.append("line_labels")
    text = textwrap.dedent("\n".join(rows)).strip("\n")
    if re.match(r"^(?:async\s+)?def\s+", text):
        tree = ast.parse(text)
        node = tree.body[0]
        if (
            len(tree.body) != 1
            or not isinstance(node, _FUNCTIONS)
            or type(node) is not type(owner)
            or node.name != owner.name
            or ast.dump(node.args) != ast.dump(owner.args)
            or (node.returns and ast.dump(node.returns))
            != (owner.returns and ast.dump(owner.returns))
            or node.body[0].lineno <= node.lineno
        ):
            raise Blocked("wrapper", "Remove the unrelated or changed function header")
        text = textwrap.dedent("\n".join(text.splitlines()[node.body[0].lineno - 1 :]))
        flags.append("matching_def")
    if len(text.splitlines()) > 24 or "\r" in text:
        raise Blocked("size", "Use at most 24 replacement lines per edit")
    prefix = old[0][: len(old[0]) - len(old[0].lstrip())]
    rows = text.splitlines()
    if not rows:
        return []
    # Align to the replaced statement, keeping relative nesting and explicit dedents.
    first = len(rows[0]) - len(rows[0].lstrip())
    aligned = []
    for row in rows:
        if not row.strip():
            aligned.append("")
            continue
        leading = row[: len(row) - len(row.lstrip())]
        if "\t" in leading or "\t" in prefix:
            raise Blocked("indent", "Use spaces for block indentation")
        depth = len(prefix) + len(leading) - first
        if depth < 0:
            raise Blocked("indent", "Replacement dedents outside its enclosing block")
        aligned.append(" " * depth + row.lstrip())
    if aligned != lines:
        flags.append("reindent")
    return aligned


def _globals_missing(text: str) -> set[str]:
    table = symtable.symtable(text, "<edit>", "exec")
    names = set(dir(builtins)) | {"__name__", "__file__", "__package__"}
    names.update(s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported())
    todo = [table]
    referenced = set()
    while todo:
        scope = todo.pop()
        todo.extend(scope.get_children())
        for s in scope.get_symbols():
            if s.is_global() and s.is_referenced():
                referenced.add(s.get_name())
    return referenced - names


def _policy(tree: ast.AST) -> Counter:
    findings = Counter()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            targets = [a.name for a in node.names]
            if isinstance(node, ast.ImportFrom):
                if node.level or "*" in targets or any(s.startswith("_") for s in targets):
                    findings["import", "Avoid relative, private or wildcard imports"] += 1
                if node.module in _ALLOWED_MODULES:
                    # Resolve the allow-listed runtime library, never the candidate project.
                    known = dir(importlib.import_module(node.module))
                    for item in targets:
                        if item not in known:
                            findings["import", f"Unknown {node.module} member {item}"] += 1
                targets = [node.module or ""]
            for name in targets:
                if name not in _ALLOWED_MODULES:
                    findings["import", f"Unsupported import {name}"] += 1
        if isinstance(node, (ast.Name, ast.Attribute)):
            name = node.id if isinstance(node, ast.Name) else node.attr
            if name in _UNSAFE or name.startswith("__"):
                findings["policy", f"Disallowed operation {name}"] += 1
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            findings["policy", "No new global or nonlocal declarations"] += 1
    return findings


def _interface(tree: ast.Module) -> tuple:
    names = []
    for n in ast.walk(tree):
        if isinstance(n, _FUNCTIONS):
            names.append((type(n).__name__, n.name, ast.dump(n.args)))
        elif isinstance(n, ast.ClassDef):
            names.append(("class", n.name))
    for n in ast.walk(tree):
        if isinstance(n, _FUNCTIONS):
            n.body = []
    return tuple(sorted(names)), ast.dump(tree)


def _validate(before: str, after: str) -> None:
    compile(after, "<edit>", "exec", dont_inherit=True)
    old = ast.parse(before)
    new = ast.parse(after)
    if ast.dump(old) == ast.dump(new):
        raise Blocked("unchanged", "No executable change. Change the faulty statement.")
    extra = _policy(new) - _policy(old)
    if extra:
        raise Blocked(*next(iter(extra)))
    if _interface(old) != _interface(new):
        raise Blocked("scope", "Keep the original definitions, signatures and module scope")
    missing = _globals_missing(after) - _globals_missing(before)
    if missing:
        raise Blocked("undefined", "Unknown identifiers: " + ", ".join(sorted(missing))[:128])


def _locate(files, blocks, change, seen, flags):
    a, b = change["start"], change["end"]
    match = next((s for s in blocks if a in s["editable"] and b in s["editable"]), None)
    if not match or not a <= b < a + 24:
        raise Blocked("range", f"Use 1-24 original lines within a function, got {a}..{b}")
    if any(x in seen for x in range(a, b + 1)):
        raise Blocked("overlap", "Use disjoint ranges in the original source")
    seen.update(range(a, b + 1))
    path = match["path"]
    line = a - match["first"] + 1
    old = match["lines"][line - 1 : line + b - a]
    owners = _owners(files[path])
    owner = owners[line]
    if any(owners.get(k) is not owner for k in range(line, line + b - a + 1)):
        raise Blocked("range", "One replacement must stay inside one function")
    new = _body(change["new_lines"], owner, old, flags)
    return {
        "path": path,
        "line": line,
        "start": a,
        "end": b,
        "old_lines": old,
        "new_lines": new,
    }


def render(files: dict[str, str], edits: list[dict]) -> dict[str, str]:
    outputs = {}
    for path in sorted({edit["path"] for edit in edits}):
        before = files[path]
        lines = before.splitlines()
        for edit in sorted(edits, key=lambda e: -e["line"]):
            if path != edit["path"]:
                continue
            i = edit["line"] - 1
            end = i + len(edit["old_lines"])
            if lines[i:end] != edit["old_lines"]:
                raise Blocked("snapshot", "Original lines no longer match")
            lines[i:end] = edit["new_lines"]
        after = "\n".join(lines) + ("\n" if before.endswith("\n") else "")
        _validate(before, after)
        outputs[path] = after
    return outputs


def _repair_indent(files, edits, flags):
    """Retry once, only for a Python parser complaint. Never synthesize a statement."""
    try:
        return render(files, edits)
    except IndentationError:
        retry = []
        for edit in edits:
            lines = edit["new_lines"]
            old = edit["old_lines"][0]
            base = len(old) - len(old.lstrip())
            if (
                len(lines) == 2
                and lines[0].endswith(":")
                and (len(lines[1]) - len(lines[1].lstrip()) == base)
            ):
                lines = [lines[0], "    " + lines[1]]
            retry.append({**edit, "new_lines": lines})
        if edits == retry:
            raise
        outputs = render(files, retry)
        edits[:] = retry
        flags.append("indent_one_child")
        return outputs


def translate(raw: str, files: dict[str, str]) -> dict:
    """Pure conversion, including failures. One invocation corresponds to one model answer."""
    blocks = inventory(files)
    flags, edits = [], []
    result = {
        "decoded": False,
        "cleaning": flags,
        "edits": edits,
        "change": "",
        "diff": "",
        "sha256": "",
        "reason": "",
        "detail": "",
    }
    try:
        data = _decode(raw, flags)
        json.dumps(data, ensure_ascii=False).encode("utf-8")
        result.update(decoded=True, change=data["change"])
        taken: set[int] = set()
        for edit in data["edits"]:
            edits.append(_locate(files, blocks, edit, taken, flags))
        edits.sort(key=lambda e: e["start"])
        outputs = _repair_indent(files, edits, flags)
        diff = "".join(make_diff(path, files[path], text) for path, text in outputs.items())
        result.update(diff=diff, sha256=sha(diff))
    except Blocked as exc:
        result.update(reason=exc.reason, detail=str(exc)[:180])
    except (SyntaxError, RecursionError, OverflowError, UnicodeError) as exc:
        problem = getattr(exc, "msg", type(exc).__name__)
        bad = getattr(exc, "text", "") or ""
        result.update(reason="syntax", detail=f"{problem}: {bad.strip()}"[:180])
    except (json.JSONDecodeError, PatchError) as exc:
        result.update(reason="shape", detail=str(exc)[:180])
    except ValueError as exc:
        result.update(reason="shape", detail=str(exc)[:180])
    return result
