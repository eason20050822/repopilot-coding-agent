"""Exercise v2 on independent source fragments, without fixture ids or repair labels."""

from __future__ import annotations

import ast
import textwrap

import pytest

from backend.engine.context import select_context
from backend.engine.feedback import analyze
from backend.engine.local import synthesize
from backend.engine.semantic import semantic_edits, signatures
from backend.indexer import RepoIndex
from backend.sandbox.patch import apply_diff

FULL = "RepoPilot-Full"


def _index(root, **modules):
    for name, source in modules.items():
        (root / (name + ".py")).write_text(textwrap.dedent(source), encoding="utf8")
    return RepoIndex.build(root, version="v2")


@pytest.mark.parametrize(
    ("rule", "expression", "replacement"),
    [
        ("floor-div", "int((mark - bias) / width)", "(mark - bias) // width"),
        ("strict-int", "isinstance(payload, int)", "type(payload) is int"),
        ("decimal-text", "decimal.Decimal(float(cell))", "decimal.Decimal(cell)"),
        ("deep-snapshot", "copy.copy(matrix)", "copy.deepcopy(matrix)"),
        ("persistent-default", "buckets.get(handle, set())", "buckets.setdefault(handle, set())"),
        (
            "persistent-default",
            "gates.get(handle, asyncio.Lock())",
            "gates.setdefault(handle, asyncio.Lock())",
        ),
        (
            "submission-order",
            "[await t for t in asyncio.as_completed(tasks)]",
            "[await t for t in tasks]",
        ),
        (
            "tie-order",
            "sorted(runs, key=lambda r: (r.tick, -r.phase))",
            "sorted(runs, key=lambda r: (r.tick, r.phase))",
        ),
    ],
)
def test_call_rewrites_produce_reversible_compilable_patches(
    tmp_path, rule, expression, replacement
):
    # AST equality tolerates redundant parentheses while detecting precedence changes.
    original = f"async def convert():\n    标注 = '中'; return {expression}  # keep\n"
    index = _index(tmp_path, helper=original)
    ctx = select_context(index, "convert", FULL, "v2")
    proposal = synthesize(index, ctx, "convert", "v2", set())
    assert proposal and proposal.rule == rule
    receipt = apply_diff(tmp_path, proposal.diff)
    edited = (tmp_path / "helper.py").read_text(encoding="utf8")
    compile(edited, "helper.py", "exec")
    assert ast.dump(ast.parse(edited)) == ast.dump(
        ast.parse(original.replace(expression, replacement))
    )
    assert "标注 = '中'" in edited and edited.endswith("  # keep\n")
    receipt.rollback()
    assert (tmp_path / "helper.py").read_text(encoding="utf8") == original


@pytest.mark.parametrize(
    ("before", "after", "rule"),
    [
        ("self.buffer = []", "self.buffer.clear()", "clear-in-place"),
        ("self.metrics = {}", "self.metrics.clear()", "clear-in-place"),
        (
            "key = normalize(handle)\nself.names.discard(handle)",
            "key = normalize(handle)\nself.names.discard(key)",
            "canonical-key",
        ),
        (
            "for send in self.sinks:\n    send(event)",
            "for send in tuple(self.sinks):\n    send(event)",
            "snapshot-iteration",
        ),
    ],
)
def test_method_edit_preserves_unrelated_code(tmp_path, before, after, rule):
    src = "class Bus:\n    def flush(self, event, handle):\n"
    original = src + textwrap.indent(before, "        ") + "\n        return event\n"
    index = _index(tmp_path, stream=original)
    ctx = select_context(index, "flush", FULL, "v2")
    proposal = synthesize(index, ctx, "flush", "v2", set())
    assert proposal and proposal.rule == rule
    apply_diff(tmp_path, proposal.diff)
    assert (tmp_path / "stream.py").read_text(encoding="utf8") == (
        src + textwrap.indent(after, "        ") + "\n        return event\n"
    )


def test_compound_key_only_uses_declared_fields_named_by_issue(tmp_path):
    index = _index(
        tmp_path,
        registry="""
            class Font:
                family: str
                weight: int
                script: str
                def identity(self):
                    return (self.family, self.weight)
        """,
    )
    ctx = select_context(index, "identity ignores SCRIPT", FULL, "v2")
    assert ctx.snippets[0].fields == ("family", "weight", "script")
    assert "script" in ctx.text  # Field hints are budgeted, not hidden from the caller.
    assert synthesize(index, ctx, "family, description and style", "v2", ()) is None
    proposal = synthesize(index, ctx, "identity ignores SCRIPT", "v2", ())
    assert proposal and proposal.rule == "key-dimension"
    assert "return (self.family, self.weight, self.script)" in proposal.diff


def test_forwarded_names_align_across_modules_with_visible_signature(tmp_path):
    index = _index(
        tmp_path,
        api="""
            from geometry import measure
            def estimate(base, rise):
                return measure(rise, base)
        """,
        geometry="def measure(base, /, rise, scale=1, *, origin=0):\n    return rise / base\n",
    )
    ctx = select_context(index, "estimate mixed rise and base", FULL, "v2")
    patch = synthesize(index, ctx, "estimate mixed rise and base", "v2", [])
    assert patch and patch.rule == "align-arguments" and patch.target == "api.py:estimate"
    assert "return measure(base, rise)" in patch.diff
    single = select_context(index, "estimate estimate api", "Baseline-SingleFile", "v2")
    assert len(single.snippets) == 1 and single.snippets[0].path == "api.py"
    assert synthesize(index, single, "estimate estimate api", "v2", ()) is None


def test_ambiguous_import_names_are_not_argument_order_evidence():
    parts = [
        ast.parse("class SQL:\n    def save(self, owner, record): pass\n"),
        ast.parse("class Disk:\n    async def save(cls, record, owner): pass\n"),
        ast.parse("db.save(record, owner)"),
    ]
    assert signatures(parts[:1]) == {"save": ("owner", "record")}
    assert signatures(parts[1:2]) == {"save": ("record", "owner")}
    assert "save" not in signatures(parts)
    assert not list(semantic_edits(parts[-1], signatures(parts), (), ""))


@pytest.mark.parametrize(
    "source",
    [
        "def __init__(self):\n    self.queue = []",
        "def reset(self):\n    self.queue = [1]",
        "def list_items(self):\n    for item in self.queue:\n        print(item)",
        "def tag(self):\n    return (self.origin, 0)",
        "save(user, flags)",
        "save(flags, user=user)",
        "save(ctx.flags, ctx.user)",
        "save(flags, flags)",
        "save(*args)",
        "isinstance(x, (int, str))",
        "Decimal(text)",
        "results.get(name, 0)",
        "asyncio.as_completed(work, timeout=1)",
        "sorted(scores, key=lambda x: (-x.score, x.id))",
    ],
)
def test_structural_near_misses_do_not_trigger(source):
    tree = ast.parse(source)
    assert not list(semantic_edits(tree, {"save": ("user", "flags")}, ("zone",), "zone"))


def test_no_test_terms_or_caller_scores_in_v2_context(tmp_path):
    source = """
        def east(): return 1
        def north(): return 2
        def south(): return 3
        def west(): return 4
    """
    index = _index(tmp_path, routes=source)
    expected = select_context(index, "private_canary", FULL, "v2")
    # The test-only name is a perfect query match and would boost west via the call graph.
    index = _index(
        tmp_path, test_secret="from routes import west\ndef private_canary(): return west()\n"
    )
    assert any(e.target == "routes.py:west" for e in index.calls)
    assert select_context(index, "private_canary", FULL, "v2") == expected
    assert "private_canary" not in expected.text
    assert "west" not in expected.text


def test_retrieval_and_edit_ranking_use_the_precise_traceback_line(tmp_path):
    source = (
        "def inspect(low, high):\n"
        "    if low < 0:\n"
        "        return False\n"
        "    return high < 7\n"
        "\n"
        "def proxy():\n"
        "    return 0\n"
    )
    index = _index(tmp_path, validate=source)
    issue = "proxy exact boundary"
    trace = analyze(
        "test_proxy.py:9: in test_invalid\nvalidate.py:4: in inspect\nE   AssertionError: mismatch",
        ["test_proxy.py::test_invalid[4]", "test_proxy.py::test_invalid[5]"],
        [],
        "v2",
    )
    assert trace.query.split().count("invalid") == 1
    assert "test_proxy.py" not in trace.query
    assert "AssertionError" in trace.query and "validate.py:4" in trace.query
    assert select_context(index, issue, FULL, "v2").snippets[0].name == "proxy"
    ctx = select_context(index, issue, FULL, "v2", trace.query)
    assert ctx.snippets[0].name == "inspect"
    first = synthesize(index, ctx, issue, "v2", (), evidence=trace.query)
    assert first and "+    return high <= 7" in first.diff
    second = synthesize(index, ctx, issue, "v2", [first.diff], evidence=trace.query)
    assert second and "+    if low <= 0:" in second.diff
    assert synthesize(index, ctx, issue, "v2", [first.diff, second.diff]) is None


def test_new_regressions_do_not_become_the_next_root_cause():
    new = "test_api.py::test_sorting"
    ev = analyze(
        "sort.py:20: in compare\nE   TypeError: broken sort\n",
        [new, "test_collection.py::test_missing_item[red]"],
        [new],
        "v2",
    )
    assert "missing_item" in ev.query
    assert all(token not in ev.query for token in ("sort", "TypeError", "red"))
    assert "sorting" in ev.summary


def test_invalid_syntax_and_equivalent_get_do_not_consume_retries(tmp_path):
    index = _index(tmp_path, a="def broken(:", b="def lookup(d, n):\n    return d.get(n)\n")
    ctx = select_context(index, "lookup", FULL, "v2")
    assert synthesize(index, ctx, "lookup", "v2", []) is None


@pytest.mark.parametrize(
    ("original", "intended"),
    [
        ("-int(x / y)", "-(x // y)"),
        ("2 * int(x / y)", "2 * (x // y)"),
        ("isinstance(x, int) == flag", "(type(x) is int) == flag"),
    ],
)
def test_nested_expressions_keep_parent_precedence(tmp_path, original, intended):
    template = "def compute(x, y, flag):\n    return {}\n"
    index = _index(tmp_path, mathbox=template.format(original))
    ctx = select_context(index, "compute", FULL, "v2")
    patch = synthesize(index, ctx, "compute", "v2", ())
    assert patch
    apply_diff(tmp_path, patch.diff)
    edited = (tmp_path / "mathbox.py").read_text(encoding="utf8")
    assert ast.dump(ast.parse(edited)) == ast.dump(ast.parse(template.format(intended)))


def test_unrelated_unary_call_does_not_imply_key_normalization():
    tree = ast.parse(
        "def remove(records, name):\n"
        "    size = len(name)\n"
        "    records.pop(name, None)\n"
        "    return size\n"
    )
    assert not list(semantic_edits(tree, {}, (), "remove"))


def test_windows_frames_filter_tests_before_scoring():
    output = "tests\\accept.py:5: in test_store\npkg\\ledger.py:6: in append\nE   ValueError: bad"
    ev = analyze(output, ["tests/accept.py::test_store"], [], "v2")
    assert "accept.py" not in ev.query
    assert "pkg/ledger.py:6" in ev.query.split()
