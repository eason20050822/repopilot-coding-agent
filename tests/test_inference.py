"""Regression tests for typed iteration, alias linking and traversal budgets."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.benchmark.catalog import lookup
from backend.indexer import RepoIndex
from backend.indexer import index as limits


def build(root: Path, code: str) -> RepoIndex:
    (root / "caller.py").write_text(code, encoding="utf-8")
    (root / "objects.py").write_text(
        "class Parcel:\n    def weigh(self): return 2\n\n"
        "class Offer:\n    def weigh(self): return 7\n",
        encoding="utf-8",
    )
    return RepoIndex.build(root)


def targets(index: RepoIndex) -> list[tuple[int, str]]:
    assert not index.warnings
    return sorted(
        (edge.line, edge.target) for edge in index.calls if edge.source.startswith("caller.py:")
    )


@pytest.mark.parametrize(
    ("case", "source", "target"),
    [
        ("001", "freight.py:book_freight", "freight.py:Parcel.gross_grams"),
        ("001", "tariffs.py:cheapest", "tariffs.py:Offer.accepts"),
        ("021", "station_display.py:departure_board", "platform_slots.py:Slot.visible"),
    ],
)
def test_inferred_edges_are_visible_in_map_graph_and_refs_only_in_v2(case, source, target):
    root = lookup(case)[1]
    original = RepoIndex.build(root, version="v1")
    upgraded = RepoIndex.build(root)
    assert original.symbols == upgraded.symbols
    assert not any(e.target == target and e.source == source for e in original.calls)
    (edge,) = [e for e in upgraded.calls if e.target == target and e.source == source]
    assert target in upgraded.repo_map()
    assert any(
        r["kind"] == "call" and r["line"] == edge.line and r["path"] == source.split(":")[0]
        for r in upgraded.refs(target)
    )


@pytest.mark.parametrize(
    "container",
    [
        "list[Box]",
        'list["Box"]',
        '"list[Box]"',
        "tuple[Box, ...]",
        "set[Box]",
        "frozenset[Box]",
        "Seq[Box]",
        "abc.Iterable[Box]",
        "t.List[Box]",
        "t.Iterator[Box]",
    ],
)
def test_typed_loops_follow_module_class_and_collection_aliases(tmp_path, container):
    (tmp_path / "api.py").write_text("from objects import Parcel as Item", encoding="utf-8")
    i = build(
        tmp_path,
        f"""\
import typing as t
import collections.abc as abc
from typing import Sequence as Seq
from api import Item as Box

def total(xs: {container}):
    alias = xs
    for row in alias:
        row.weigh()
    return sum(row.weigh() for row in xs)
""",
    )
    assert targets(i) == [(9, "objects.py:Parcel.weigh"), (10, "objects.py:Parcel.weigh")]


@pytest.mark.parametrize(
    "container",
    [
        "list",
        "list[Parcel | Offer]",
        "tuple[Parcel, Offer]",
        "dict[str, Parcel]",
        "list[factory()]",
        'list["not valid]"]',
        "Custom[Parcel]",
        "list[Offer().Parcel]",
    ],
)
def test_unknown_or_mixed_receivers_are_not_guessed(tmp_path, container):
    i = build(
        tmp_path,
        f"""\
from objects import Offer, Parcel
def total(xs: {container}):
    return [p.weigh() for p in xs]
""",
    )
    assert targets(i) == []


def test_shadowed_builtin_and_dynamic_receiver_are_not_inferred(tmp_path):
    i = build(
        tmp_path,
        """\
from objects import Parcel
class list: pass
def total(xs: list[Parcel], p: Parcel):
    for row in xs:
        row.weigh()
    getattr(p, 'weigh')()
    p()
""",
    )
    assert targets(i) == []


def test_nested_comprehensions_and_lambda_arguments_never_escape(tmp_path):
    i = build(
        tmp_path,
        """\
from objects import Offer, Parcel
def total(item: Offer, xs: list[Parcel]):
    seen = {item.weigh() for item in xs}
    copies = {x.weigh(): y.weigh() for x in xs for y in xs if y.weigh()}
    filtered = [x.weigh() for x in xs if x.weigh()]
    item.weigh()
    unrelated = lambda item: item.weigh()
    x.weigh()
    return item.weigh()
""",
    )
    assert targets(i) == [
        (3, "objects.py:Parcel.weigh"),
        (4, "objects.py:Parcel.weigh"),
        (5, "objects.py:Parcel.weigh"),
        (6, "objects.py:Offer.weigh"),
        (9, "objects.py:Offer.weigh"),
    ]
    # Multiple calls on one line form a single graph edge but preserve reference columns.
    refs = [r for r in i.refs("objects.py:Parcel.weigh") if r["line"] == 4]
    assert len({r["column"] for r in refs}) == 3


def test_for_target_type_is_snapshotted_and_reassignment_clears_stale_bindings(tmp_path):
    i = build(
        tmp_path,
        """\
from objects import Offer, Parcel
def total(xs: list[Parcel], ys):
    for item in xs:
        alias = item
        alias.weigh()
        item.weigh()
        item = unknown()
        item.weigh()
    item.weigh()
    xs = ys
    for item in xs:
        item.weigh()
    item: Offer = allocate()
    item.weigh()
""",
    )
    assert targets(i) == [
        (5, "objects.py:Parcel.weigh"),
        (6, "objects.py:Parcel.weigh"),
        (14, "objects.py:Offer.weigh"),
    ]


def test_forward_class_async_for_and_varargs(tmp_path):
    i = build(
        tmp_path,
        """\
from typing import AsyncIterator
async def consume(seq: 'AsyncIterator[Data]'):
    async for item in seq:
        item.flush()

def run(*args: Data):
    return [x.flush() for x in args]
class Data:
    def flush(self): pass
""",
    )
    assert targets(i) == [(4, "caller.py:Data.flush"), (7, "caller.py:Data.flush")]


def test_reexport_cycle_does_not_bind_an_unrelated_method(tmp_path):
    (tmp_path / "left.py").write_text("from right import Row", encoding="utf-8")
    (tmp_path / "right.py").write_text("from left import Row", encoding="utf-8")
    i = build(
        tmp_path,
        """\
from left import Row
def report(rows: list[Row]):
    return [x.weigh() for x in rows]
""",
    )
    assert targets(i) == []


def test_loop_alias_does_not_escape_a_possibly_empty_loop(tmp_path):
    i = build(
        tmp_path,
        """\
from objects import Parcel, Offer
def total(xs: list[Parcel], saved: Offer):
    saved.weigh()
    for p in xs:
        saved = p
        saved.weigh()
    saved.weigh()
""",
    )
    assert targets(i) == [(3, "objects.py:Offer.weigh"), (6, "objects.py:Parcel.weigh")]


def test_missing_root_is_not_treated_as_empty_repository(tmp_path):
    with pytest.raises(ValueError, match="directory"):
        RepoIndex.build(tmp_path / "absent")


def test_unknown_version_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="version"):
        RepoIndex.build(tmp_path, version="v0")


@pytest.mark.parametrize(
    ("field", "expected"),
    [
        ("_MAX_DIRECTORIES", "Directory index limit"),
        ("_MAX_ENTRIES", "Directory entry limit"),
        ("_MAX_DEPTH", "Depth limit"),
    ],
)
def test_tree_is_bounded_even_without_python_sources(tmp_path, monkeypatch, field, expected):
    monkeypatch.setattr(limits, field, 1)
    deep = tmp_path / "deep" / "child"
    deep.mkdir(parents=True)
    (tmp_path / "extra.txt").touch()
    for n in range(3):
        (deep / f"unused{n}.txt").touch()
    result = RepoIndex.build(tmp_path)
    assert not result.files
    assert any(expected in w for w in result.warnings)


def test_ast_budget_keeps_code_readable_without_exposing_partial_edges(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "_MAX_MODULE_NODES", 20)
    (tmp_path / "oversized.py").write_text("flag = True\n" * 25)
    (tmp_path / "ok.py").write_text("def ok(): return 1\n")
    index = RepoIndex.build(tmp_path)
    assert [s.name for s in index.symbols] == ["ok"]
    assert index.slice("oversized.py", 1, 1) == "flag = True"
    assert index.warnings == ["oversized.py: AST node budget exceeded"]


def test_combined_ast_budget_stops_loading_more_modules(tmp_path, monkeypatch):
    monkeypatch.setattr(limits, "_MAX_TOTAL_NODES", 7)
    for name in ("a", "b", "c"):
        (tmp_path / f"{name}.py").write_text("flag = 1\n")
    index = RepoIndex.build(tmp_path)
    assert list(index.files) == ["a.py", "b.py"]
    assert index.warnings == ["b.py: AST node budget exceeded"]
