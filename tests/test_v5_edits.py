"""Exercises independent toy programs. No benchmark imports or model calls."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from backend.harness_v4.edits import sha
from backend.harness_v5.edits import distance, translate
from backend.harness_v5.symbols import Symbols
from backend.sandbox import Workspace
from backend.sandbox.patch import PatchError, apply_diff

SOURCE = """\
def absolute(value):
    if value > 0:  # preserve this annotation
        return -value
    return value
"""


def propose(*edits, files=None, source=SOURCE):
    data = {"change": "Correct the rule", "edits": [dict(site=k, code=v) for k, v in edits]}
    return translate(json.dumps(data), files or {"helper.py": source})


def test_precise_guard_and_return_with_duplicate_sibling_names():
    row = propose(("absolute.if", "if value < 0:"), ("absolute.return~2", "return +value"))
    assert row["reason"] == "" and row["cost"] == 4
    assert sha(row["diff"]) == row["sha256"]
    assert "+    if value < 0:  # preserve this annotation" in row["diff"]
    assert "+    return +value" in row["diff"]
    assert [e["op"] for e in row["edits"]] == ["guard_condition", "replace_expr"]
    assert row["cleaning"] == ["remove_header", "narrow_value"]


def test_site_requires_scope_source_and_signature():
    f = {"helper.py": "def split(positive):\n    if positive:\n        return 1\n    return 1\n"}
    s = Symbols(f)
    left, right = s.index["split.return"], s.index["split.return~2"]
    assert left.source == right.source and left.signature != right.signature
    assert s.resolve(right.locator()) == right
    for token in right.locator():
        with pytest.raises(ValueError, match="Stale"):
            s.resolve({**right.locator(), token: "modified"})
    stale = Symbols({"helper.py": f["helper.py"] + "# new source\n"})
    with pytest.raises(ValueError, match="Stale"):
        stale.resolve(left.locator())


def test_method_nested_decorator_and_repeated_file_names():
    content = """\
class A:
    @staticmethod
    def calc(x):
        def helper(z):
            return z
        return helper(x)
class B:
    def calc(self, y):
        return y
"""
    table = Symbols({"second.py": content, "first.py": content})
    assert table.functions["first.py::A.calc"]["first"] == 2
    assert table.index["A.calc.helper.return"].symbol == "first.py::A.calc.helper"
    assert table.index["B.calc.return~2"].symbol == "second.py::B.calc"
    assert "A.calc.helper.return |            return z" in table.display()


def test_two_files_one_transaction_and_exact_rollback(tmp_path: Path):
    files = {"lib/a.py": SOURCE, "b.py": "# module\ndef flip(值): return -值\n"}
    for key, text in files.items():
        target = tmp_path / key
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(text.encode())
    row = propose(("absolute.if", "value < 0"), ("flip.return", "值"), files=files)
    assert row["diff"].count("--- a/") == 2
    with Workspace(tmp_path) as copy:
        receipt = apply_diff(copy.root, row["diff"])
        assert "return 值" in copy.resolve("b.py").read_text(encoding="utf8")
        assert "value < 0" in copy.resolve("lib/a.py").read_text(encoding="utf8")
        receipt.rollback()
        assert all(copy.resolve(k).read_bytes() == v.encode() for k, v in files.items())
        copy.resolve("lib/a.py").write_bytes(b"def changed(): pass\n")
        with pytest.raises(PatchError):
            apply_diff(copy.root, row["diff"])
        assert copy.resolve("b.py").read_bytes() == files["b.py"].encode()
    assert all((tmp_path / k).read_bytes() == v.encode() for k, v in files.items())


def test_host_owns_indent_and_respects_neighboring_comment():
    row = propose(("absolute.return~2", "if value is None:\n    return 0\nreturn value"))
    assert not row["reason"]
    assert "+    if value is None:\n+        return 0" in row["diff"]
    assert row["edits"][0]["op"] == "update_stmt"


def test_legitimate_swap_is_two_way_and_atomic():
    code = "def build(log):\n    log.append(2)\n    log.append(1)\n    return log\n"
    row = propose(("build.append", "SWAP_NEXT"), source=code)
    assert row["cost"] == 2 and row["edits"][0]["op"] == "swap_order"
    assert row["edits"][0]["pieces"][1]["old"] == "log.append(1)"
    assert (
        propose(("build.append", "SWAP_NEXT"), ("build.append~2", "log.append(0)"), source=code)[
            "reason"
        ]
        == "overlap"
    )
    assert (
        propose(("build.append", "SWAP_NEXT"), source=code.replace("(2)", "(2) # note"))["reason"]
        == "scope"
    )
    assert propose(("absolute.return", "SWAP_NEXT"))["reason"] == "scope"


def test_rhs_augmented_assignment_replaces_operator_only_by_replacing_statement():
    text = "def score(x):\n    y = x\n    y += 2\n    return y\n"
    row = propose(("score.y", "y = abs(x)"), ("score.y~2", "y -= 2"), source=text)
    assert [e["op"] for e in row["edits"]] == ["replace_expr", "update_stmt"]
    assert "+    y = abs(x)\n+    y -= 2" in row["diff"]


@pytest.mark.parametrize(
    ("replacement", "ok"),
    [("items[1:]", True), ("for x in items[1:]:", True), ("for z in items:", False)],
)
def test_iterable_header(replacement, ok):
    row = propose(
        ("total.for", replacement),
        source="def total(items):\n    n = 0\n    for x in items:\n        n += x\n    return n\n",
    )
    assert bool(row["diff"]) is ok
    if ok:
        assert "+    for x in items[1:]:" in row["diff"]


@pytest.mark.parametrize(
    "path",
    [
        "../app.py",
        "/app.py",
        "..\\app.py",
        "test_helper.py",
        "app/test.py",
        "tests/a.py",
        "conftest.py",
        "a//b.py",
        ".env",
        "C:/app.py",
        "a/./b.py",
    ],
)
def test_non_production_cannot_be_anchored(path):
    with pytest.raises(ValueError):
        Symbols({path: SOURCE})


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "{}",
        r'{"change":"a","edits":[]}',
        "[]",
        r'{"change":"a","change":"b","edits":[]}',
        r'{"change":"bad","edits":[{"site":2,"code":"0"}]}',
        r'{"change":"bad","edits":[{"site":"absolute.return","code":"0","line":1}]}',
        r'{"change":"bad","edits":[{"site":"absolute.return","code":"\ud800"}]}',
        r'{"change":"bad","edits":[{"site":"absolute.return","code":""}]}',
        "[]" * 18000,
    ],
)
def test_json_is_bounded_and_closed(raw):
    result = translate(raw, {"helper.py": SOURCE})
    assert not result["decoded"] and not result["diff"] and result["reason"]


def test_harmless_fences_and_statement_shell():
    data = json.dumps(
        {
            "change": "sign",
            "edits": [
                {
                    "site": "absolute.return",
                    "code": "~~~python\nreturn value\n~~~".replace("~", chr(96)),
                }
            ],
        }
    )
    row = translate(chr(96) * 3 + "json\n" + data + "\n" + chr(96) * 3, {"helper.py": SOURCE})
    assert row["cleaning"] == ["outer_fence", "code_fence", "narrow_value"]
    assert row["cost"] > 0


@pytest.mark.parametrize(
    ("site", "code", "blocked"),
    [
        ("miss", "value", "anchor"),
        ("absolute.return", "return -value", "unchanged"),
        ("absolute.return", "missing + value", "undefined"),
        ("absolute.return", "return (", "syntax"),
        ("absolute.return", "value = 3", "scope"),
        ("absolute.return", "import sys\nreturn 0", "policy"),
        ("absolute.return", "return open('demo')", "policy"),
        ("absolute.return", "return __import__('x')", "policy"),
        ("absolute.return", "return type(value).__dict__", "policy"),
        ("absolute.return", "return getattr(value, 'a')", "policy"),
        ("absolute.return", "return globals()", "policy"),
        ("absolute.return", "return pytest.exit()", "policy"),
        ("absolute.return", "return eval('0')", "policy"),
        ("absolute.return", "return value.__class__", "policy"),
        ("absolute.return", "return value\nwhile True: pass", "policy"),
        ("absolute.if", "if value:\n    return 4", "syntax"),
        ("absolute.if", "while value:", "scope"),
        ("absolute.return", "a=1\nb=2\nc=3\nreturn a", "size"),
        ("absolute.return", "a" * 1025, "size"),
    ],
)
def test_no_output_leaks_from_rejected_transaction(site, code, blocked):
    row = propose((site, code))
    assert row["reason"] == blocked
    assert not row["cost"] and not row["diff"] and not row["sha256"]


def test_global_missing_in_sibling_does_not_mask_new_reference():
    code = "def broken(x):\n    return missing(x)\n\n" + SOURCE
    result = propose(("absolute.return", "missing(value)"), source=code)
    assert result["reason"] == "undefined"


def test_lambda_key_keeps_lexical_scope_and_checks_nested_reads():
    code = "def by_length(xs):\n    result = sorted(xs)\n    return result\n"
    site = "by_length.result"
    assert propose((site, "sorted(xs, key=lambda x: len(x))"), source=code)["diff"]
    assert (
        propose((site, "sorted(xs, key=lambda x: len(typo))"), source=code)["reason"] == "undefined"
    )
    assert propose((site, "sorted(xs, key=lambda x: open(x))"), source=code)["reason"] == "policy"


def test_swap_a_simple_assert_rewrites_its_entire_statement():
    text = "def run(x):\n    assert x > 0\n    x += 1\n    return x\n"
    result = propose(("run.assert", "SWAP_NEXT"), source=text)
    assert result["diff"] and result["edits"][0]["pieces"][1]["new"] == "assert x > 0"


def test_never_allow_one_good_edit_to_escape_a_bad_pair():
    row = propose(("absolute.if", "value < 0"), ("absolute.return", "not_defined"))
    assert not row["diff"] and row["reason"] == "undefined"
    assert (
        propose(("absolute.if", "value < 0"), ("absolute.if", "value == 2"))["reason"] == "overlap"
    )
    assert propose(*([("absolute.return", "1")] * 3))["reason"] == "shape"


def test_use_before_assignment_or_missing_else_binding():
    src = "def f(x):\n    y = x\n    return y\n"
    assert propose(("f.y", "y + x"), source=src)["reason"] == "undefined"
    assert propose(("f.y", "if x: y = -x"), source=src)["reason"] == "undefined"
    assert propose(("f.y", "if x:\n    y = -x\nelse:\n    y = 0"), source=src)["diff"]
    assert propose(("f.y", "[v * 2 for v in x]"), source=src)["diff"]


def test_whole_file_guard_rejects_one_line_module_in_memory():
    report = propose(("flip.return", "x"), source="def flip(x): return -x\n")
    assert report["reason"] == "anchor" and "Whole-file" in report["detail"]
    assert not report["diff"]


def test_distance_ignores_whitespace_and_type_equal_literals_are_distinct():
    def expr(s):
        return ast.parse(s, mode="eval")

    assert distance(expr("x+1"), expr("x + 1")) == 0
    assert distance(expr("x+1"), expr("x - 1")) == 1
    assert distance(expr("x+1"), expr("x + True")) == 1
