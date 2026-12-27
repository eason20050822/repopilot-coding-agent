"""Small, reusable repair templates over Python expressions.

The solver only sees production snippets and the user's issue. Each edit
targets an AST span. No fixture ids, paths or reference patches are used.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from dataclasses import dataclass


@dataclass(frozen=True)
class Edit:
    node: ast.AST
    replacement: str
    score: int
    rule: str
    reason: str


_BOUNDARY = {
    ast.Lt: "<=",
    ast.Gt: ">=",
    ast.LtE: "<",
    ast.GtE: ">",
}
_BINARY = {
    ast.Add: "-",
    ast.Sub: "+",
    ast.Mult: "/",
    ast.Div: "//",
    ast.FloorDiv: "/",
    ast.BitAnd: "|",
    ast.BitOr: "&",
}
_TAIL = {
    "append": "extend",
    "extend": "append",
    "lower": "casefold",
    "lstrip": "strip",
    "rstrip": "strip",
    "match": "fullmatch",
    "search": "fullmatch",
    "split": "rsplit",
    "rsplit": "split",
    "find": "rfind",
    "rfind": "find",
}
_FUNCTIONS = {
    "min": "max",
    "max": "min",
    "all": "any",
    "any": "all",
    "round": "int",
    "int": "float",
}


def _expr(tree: ast.expr) -> str:
    text = ast.unparse(tree)
    if isinstance(tree, (ast.Name, ast.Constant, ast.Call, ast.Subscript, ast.Attribute)):
        return text
    return f"({text})"


def expression_edits(node: ast.AST, issue: str) -> Iterator[Edit]:
    """Enumerate reversible, one-location hypotheses in deterministic order."""
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        op = type(node.ops[0])
        a, b = _expr(node.left), _expr(node.comparators[0])
        if op in _BOUNDARY:
            exact = re.search(
                r"\b(inclusive|exact\w*|equal\w*|limit|threshold|at least|expiry|expires?|end)\b",
                issue,
            )
            yield Edit(
                node,
                f"{a} {_BOUNDARY[op]} {b}",
                9 if exact else 5,
                "boundary",
                "检查比较条件是否错误排除了等于阈值的输入。",
            )
        elif op in (ast.Eq, ast.NotEq, ast.In, ast.NotIn):
            opposite = {ast.Eq: "!=", ast.NotEq: "==", ast.In: "not in", ast.NotIn: "in"}
            yield Edit(
                node, f"{a} {opposite[op]} {b}", 2, "predicate", "检查相等或成员判断的方向。"
            )
    elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        a, b = _expr(node.left), _expr(node.right)
        if isinstance(node.op, ast.FloorDiv):
            yield Edit(
                node,
                f"-(-{a} // {b})",
                8 if re.search("partial|page|ceiling|round up", issue) else 4,
                "ceil-div",
                "对有余数的分组使用向上取整。",
            )
        if b == "1" and isinstance(node.op, (ast.Add, ast.Sub)):
            yield Edit(node, a, 5, "remove-offset", "移除可能多算或少算的一项。")
        yield Edit(
            node, f"{a} {_BINARY[type(node.op)]} {b}", 2, "arithmetic", "检验二元运算的方向与精度。"
        )
    elif isinstance(node, ast.BoolOp):
        joiner = " or " if isinstance(node.op, ast.And) else " and "
        yield Edit(
            node,
            joiner.join(_expr(item) for item in node.values),
            3,
            "boolean",
            "检查多个约束是否需要同时满足。",
        )
        if isinstance(node.op, ast.Or) and len(node.values) == 2:
            a, b = map(_expr, node.values)
            if isinstance(node.values[0], (ast.Name, ast.Attribute, ast.Subscript)):
                yield Edit(
                    node,
                    f"{a} if {a} is not None else {b}",
                    7,
                    "preserve-falsy",
                    "只对缺失值使用默认值，保留 0、空串和 False。",
                )
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield Edit(node, _expr(node.operand), 2, "negation", "验证条件是否被多取反了一次。")
    elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
        upper = node.slice.upper
        if isinstance(upper, (ast.Name, ast.Attribute)):
            yield Edit(
                upper, _expr(upper) + " + 1", 6, "slice-end", "切片的右端点默认不包含在结果中。"
            )
    elif isinstance(node, ast.Call):
        func = node.func
        if isinstance(func, ast.Name) and func.id in _FUNCTIONS:
            yield Edit(
                func, _FUNCTIONS[func.id], 3, "builtin", "检验聚合函数或数值转换是否保留所需语义。"
            )
        if isinstance(func, ast.Name) and func.id == "range" and node.args:
            end = node.args[min(1, len(node.args) - 1)]
            yield Edit(
                end, f"{_expr(end)} + 1", 6, "range-end", "检查 range 是否漏掉最后一个元素。"
            )
        if isinstance(func, ast.Attribute):
            owner = _expr(func.value)
            if func.attr in _TAIL:
                yield Edit(
                    func,
                    f"{owner}.{_TAIL[func.attr]}",
                    4,
                    "method",
                    "检查字符串、正则或集合方法是否符合输入约定。",
                )
            if func.attr in {"split", "rsplit"} and len(node.args) == 1 and not node.keywords:
                yield Edit(
                    node,
                    f"{owner}.{func.attr}({_expr(node.args[0])}, 1)",
                    7,
                    "split-once",
                    "仅切分一个分隔符，保留值内部其余字符。",
                )
            if func.attr in {"get", "pop"} and len(node.args) == 1:
                yield Edit(
                    node,
                    f"{owner}.{func.attr}({_expr(node.args[0])}, None)",
                    1,
                    "missing-key",
                    "对不存在的键使用显式缺省值。",
                )
    elif isinstance(node, ast.If) and isinstance(node.test, (ast.Name, ast.Attribute)):
        test = _expr(node.test)
        yield Edit(node.test, f"{test} is not None", 5, "presence", "区分未提供与值为零两种状态。")


def edits(tree: ast.Module, issue: str, version: str) -> Iterator[Edit]:
    for node in ast.walk(tree):
        yield from expression_edits(node, issue.casefold())
