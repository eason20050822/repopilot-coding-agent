"""Find loss of context at codec, regular-expression and delimiter boundaries."""

from __future__ import annotations

import ast
from collections.abc import Iterator

from .model import Change, Plan, Scope, one, same, simple


def _stream(s: Scope, loop: ast.For) -> Iterator[Plan]:
    if not isinstance(loop.target, ast.Name):
        return
    # The loop variable changes type. Reject other uses of the original bytes/text.
    reads = [
        n
        for stmt in loop.body
        for n in ast.walk(stmt)
        if isinstance(n, ast.Name) and n.id == loop.target.id
    ]
    conversions = []
    for ref in reads:
        parent = s.unit.parents.get(ref)
        if isinstance(parent, (ast.If, ast.UnaryOp)) and (
            isinstance(parent, ast.If) or isinstance(parent.op, ast.Not)
        ):
            continue
        if not isinstance(parent, ast.Attribute) or parent.attr not in {"encode", "decode"}:
            return
        call = s.unit.parents[parent]
        if not isinstance(call, ast.Call) or len(call.args) > 2:
            return
        if not all(
            isinstance(v, ast.Constant) for v in [*call.args, *(k.value for k in call.keywords)]
        ):
            return
        conversions.append(call)
    if len(conversions) != 1:
        return
    call = conversions[0]
    method = "iter" + call.func.attr
    module, imports = s.require("codecs", loop)
    args = [ast.unparse(loop.iter), *(ast.unparse(a) for a in call.args)]
    if not call.args and not any(k.arg == "encoding" for k in call.keywords):
        args.append("'utf-8'")
    args.extend(ast.unparse(k) for k in call.keywords)
    yield Plan(
        "incremental-codec",
        "在整个可迭代对象上保持编解码器状态，沿用原编码和错误策略。",
        29,
        (
            Change(call, loop.target.id),
            Change(loop.iter, f"{module}.{method}({', '.join(args)})"),
            *imports,
        ),
    )


def _literal(s: Scope, intent: set[str]) -> Iterator[Plan]:
    module = s.module("re")
    if not module:
        return
    for call in s.calls:
        if not isinstance(call.func, ast.Attribute) or not call.args:
            continue
        if ast.unparse(call.func.value) != module or call.func.attr not in {
            "compile",
            "match",
            "search",
            "fullmatch",
            "findall",
            "finditer",
            "sub",
            "split",
        }:
            continue
        pattern = call.args[0]
        if isinstance(pattern, ast.Name):
            pattern = s.defined.get(pattern.id, pattern)
        holes = [item.value for item in ast.walk(pattern) if isinstance(item, ast.FormattedValue)]
        if not holes and not isinstance(pattern, (ast.Constant, ast.JoinedStr)):
            holes = [pattern]
        for value in holes:
            expr = s.defined.get(value.id, value) if isinstance(value, ast.Name) else value
            if isinstance(expr, ast.Call) and ast.unparse(expr.func) == f"{module}.escape":
                continue
            if (
                isinstance(expr, ast.Call)
                and isinstance(expr.func, ast.Attribute)
                and (expr.func.attr == "join" and len(expr.args) == 1)
            ):
                seq = expr.args[0]
                if any(isinstance(n, ast.Attribute) and n.attr == "escape" for n in ast.walk(seq)):
                    continue
                yield one(
                    "escape-components",
                    "只转义动态模式的各个成员，保留分隔符、边界与标志。",
                    30 if "literal" in intent else 12,
                    seq,
                    f"map({module}.escape, {ast.unparse(seq)})",
                )
            elif simple(value) and "literal" in intent:
                yield one(
                    "escape-value",
                    "对动态插入的文本做正则字面转义。",
                    25,
                    value,
                    f"{module}.escape({ast.unparse(value)})",
                )


def _partition(s: Scope, call: ast.Call) -> Iterator[Plan]:
    if not isinstance(call.func, ast.Attribute) or len(call.args) != 1:
        return
    for stmt, left, right in s.bindings:
        if call is not right or not isinstance(left, ast.Tuple) or len(left.elts) != 3:
            continue
        if not all(isinstance(n, ast.Name) for n in left.elts):
            continue
        prefix, mark, suffix = (n.id for n in left.elts)
        for guard in s.calls:
            # Infer a higher-level delimiter from an existing prefix constraint.
            if not (
                isinstance(guard.func, ast.Attribute)
                and guard.func.attr == "endswith"
                and guard.lineno > call.lineno
                and same(guard.func.value, left.elts[0])
                and len(guard.args) == 1
                and isinstance(guard.args[0], ast.Constant)
                and isinstance(guard.args[0].value, (bytes, str))
                and guard.args[0].value
                and not same(guard.args[0], call.args[0])
            ):
                continue
            head, gap, tail = map(s.unit.fresh, ("head", "gap", "tail"))
            new = (
                f"{head}, {gap}, {tail} = {ast.unparse(call.func.value)}.rpartition({ast.unparse(guard.args[0])})\n"
                f"{prefix}, {mark}, {suffix} = {tail}.partition({ast.unparse(call.args[0])})\n"
                f"{prefix} = {head} + {gap} + {prefix}"
            )
            yield one(
                "scope-separator", "从前缀校验推断外层分隔符，只对末段执行内层切分。", 28, stmt, new
            )


def _protected(s: Scope, call: ast.Call) -> Iterator[Plan]:
    if len(call.args) != 1 or call.keywords or not isinstance(call.func, ast.Attribute):
        return
    boundaries = {
        a: b
        for kind, a, b in (f for f in s.facts if len(f) == 3)
        if kind == "pair" and not a.isalnum() and not b.isalnum()
    }
    if not boundaries or len(boundaries) > 5 or not simple(call.func.value):
        return
    stmt = next((n for n in s.unit.ancestors(call) if isinstance(n, ast.stmt)), None)
    if not stmt or not isinstance(stmt, (ast.Return, ast.Assign, ast.AnnAssign)):
        return
    # Generate an iterative scanner using *only* the pairs checked in this module.
    # Delimiters can be dynamic and multi-character. Preserve the original slices.
    helper = s.unit.fresh("split_fields")
    scan = (
        f"def {helper}(text, sep):\n"
        "    if not sep:\n"
        "        return text.split(sep)\n"
        f"    pairs = {boundaries!r}\n"
        "    fields = []\n"
        "    closing = None\n"
        "    start = pos = 0\n"
        "    while pos < len(text):\n"
        "        ch = text[pos]\n"
        "        if closing is not None:\n"
        "            if ch == '\\\\':\n"
        "                pos += 1\n"
        "            elif ch == closing:\n"
        "                closing = None\n"
        "        elif text.startswith(sep, pos):\n"
        "            fields.append(text[start:pos])\n"
        "            start = pos = pos + len(sep)\n"
        "            continue\n"
        "        elif ch in pairs:\n"
        "            closing = pairs[ch]\n"
        "        pos += 1\n"
        "    fields.append(text[start:])\n"
        "    return fields"
    )
    expr = f"{helper}({ast.unparse(call.func.value)}, {ast.unparse(call.args[0])})"
    yield Plan(
        "protected-delimiters",
        "从同模块的首尾校验提取定界符，只切分受保护片段之外的文本。",
        24,
        (Change(call, expr), Change(stmt, scan, True)),
    )


def text_edits(s: Scope, intent: set[str]) -> Iterator[Plan]:
    for loop in s.loops:
        yield from _stream(s, loop)
    yield from _literal(s, intent)
    for call in s.calls:
        if not isinstance(call.func, ast.Attribute):
            continue
        method = call.func.attr
        if method == "partition":
            yield from _partition(s, call)
        if method == "split":
            yield from _protected(s, call)
        if method in {"lstrip", "rstrip"} and len(call.args) == 1:
            sub = "removeprefix" if method == "lstrip" else "removesuffix"
            yield one(
                "exact-affix",
                "strip 按字符集合去除，尝试只移除完整前后缀。",
                18,
                call.func,
                f"{ast.unparse(call.func.value)}.{sub}",
            )
