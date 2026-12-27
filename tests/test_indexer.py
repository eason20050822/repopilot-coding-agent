"""Contract and adversarial tests for the import-free repository index."""

import json
import os
from pathlib import Path

import pytest

from backend.indexer import RepoIndex


def write(root: Path, path: str, text: str) -> Path:
    file = root / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    return file


@pytest.fixture
def index(tmp_path: Path) -> RepoIndex:
    write(tmp_path, "pkg/__init__.py", "from .prices import cents as quote\n")
    write(
        tmp_path,
        "pkg/prices.py",
        """
def cents(cost: float, /, *, factor: int = 100) -> int:
    return int(cost * factor)
""",
    )
    write(
        tmp_path,
        "pkg/cart.py",
        """
from .prices import cents as scale

class Cart:
    async def total(self, cost: float) -> int:
        return self.price(cost)

    def price(self, cost):
        return scale(cost)
""",
    )
    write(
        tmp_path,
        "service.py",
        """
import pkg.cart as cart
from pkg import quote

def checkout(user):
    basket = cart.Cart()
    return basket.price(quote(user.cost))
""",
    )
    write(tmp_path, "unrelated.py", "def cents(value): return value\n")
    return RepoIndex.build(tmp_path)


def test_graph_serialization_and_signature(index):
    graph = json.loads(json.dumps(index.as_dict()))
    assert set(graph) == {"files", "symbols", "imports", "calls", "warnings"}
    assert graph["warnings"] == []
    cents = next(s for s in graph["symbols"] if s["id"] == "pkg/prices.py:cents")
    assert cents["signature"] == "def cents(cost: float, /, *, factor: int=100) -> int"
    assert cents["start"] == 2 and cents["end"] == 3
    total = next(s for s in graph["symbols"] if s["qualname"] == "Cart.total")
    assert total["kind"] == "async_method"
    assert total["signature"] == "async def total(self, cost: float) -> int"
    assert {"source": "pkg/cart.py", "target": "pkg/prices.py", "line": 2} in graph["imports"]
    assert {"source": "service.py", "target": "pkg/cart.py", "line": 2} in graph["imports"]


def test_alias_reexport_and_method_calls_are_resolved(index):
    calls = {(edge.source, edge.target) for edge in index.calls}
    assert calls == {
        ("service.py:checkout", "pkg/cart.py:Cart"),
        ("service.py:checkout", "pkg/cart.py:Cart.price"),
        ("service.py:checkout", "pkg/prices.py:cents"),
        ("pkg/cart.py:Cart.price", "pkg/prices.py:cents"),
        ("pkg/cart.py:Cart.total", "pkg/cart.py:Cart.price"),
    }
    refs = index.refs("pkg/prices.py:cents")
    assert {ref["path"] for ref in refs if ref["kind"] == "call"} == {"pkg/cart.py", "service.py"}
    assert {ref["kind"] for ref in index.refs("scale")} == {"call", "import"}
    assert [ref["kind"] for ref in index.refs("unrelated.py:cents")] == ["definition"]
    assert index.refs("does_not_exist") == []


def test_exact_symbol_match_and_one_hop_only(tmp_path):
    write(
        tmp_path,
        "chain.py",
        """
def a(): return b()
def b(): return calculateTotals()
def calculateTotals(): return d()
def d(): return e()
def e(): return 0
""",
    )
    index = RepoIndex.build(tmp_path)
    hits = index.search("calculateTotals", limit=3)
    assert hits[0].name == "calculateTotals"
    assert {s.name for s in hits[1:]} == {"b", "d"}
    assert index.search("totals", limit=1)[0].name in {"calculateTotals", "b"}
    assert index.search("totals", limit=0) == []
    assert index.search("totals", version="v1") == index.search("totals")
    with pytest.raises(ValueError):
        index.search("totals", version="unknown")


def test_repo_map_and_budget(index):
    text = index.repo_map()
    assert "pkg/prices.py" in text and "Cart.total" in text
    assert "-> pkg/cart.py:Cart.price" in text
    assert "return int(cost" not in text
    assert "imports pkg/prices.py" in text
    for chars in (0, 3, 15, 42, 80, 470):
        small = index.repo_map(chars)
        assert len(small) <= chars
        assert set(small.splitlines()) <= set(text.splitlines())


def test_src_layout_inner_scopes_and_shadowing(tmp_path):
    write(tmp_path, "src/lib/a.py", "def decode(x): return int(x)")
    write(
        tmp_path,
        "src/lib/b.py",
        """
from lib.a import decode
def convert(value):
    def apply(x): return decode(x)
    return apply(value)
def shadow(decode): return decode()
""",
    )
    index = RepoIndex.build(tmp_path)
    assert {(x.source, x.target) for x in index.calls} == {
        ("src/lib/b.py:convert", "src/lib/b.py:convert.apply"),
        ("src/lib/b.py:convert.apply", "src/lib/a.py:decode"),
    }


def test_snapshot_never_executes_or_rereads_source(tmp_path):
    path = write(tmp_path, "程序.py", 'raise RuntimeError("never run")\n名字 = "甲"; fn(名字)\n')
    write(tmp_path, "broken.py", "def broken(!")
    write(tmp_path, ".venv/site.py", "secret = True")
    write(tmp_path, "node_modules/vendor.py", "secret = True")
    write(tmp_path, "build/cache.py", "secret = True")
    write(tmp_path, "notes.txt", "ignore")
    index = RepoIndex.build(tmp_path)
    path.unlink()
    assert set(index.files) == {"程序.py", "broken.py"}
    assert index.slice("程序.py", 2, 2) == '名字 = "甲"; fn(名字)'
    assert index.refs("fn")[0]["column"] == 11
    assert index.warnings == ["broken.py:1 SyntaxError"]
    assert index.search("anything") == []
    for invalid in ("../notes.txt", "notes.txt", str(path), "./程序.py", "..\\程序.py"):
        with pytest.raises(ValueError):
            index.slice(invalid, 1, 2)
    for start, end in ((0, 2), (-1, 2), (3, 2)):
        with pytest.raises(ValueError):
            index.slice("程序.py", start, end)


def test_hardlinks_and_oversized_files_are_excluded(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    outside = write(tmp_path, "outside.py", "secret = True")
    os.link(outside, root / "innocent.py")
    (root / "large.py").write_bytes(b"x" * 1_048_577)
    index = RepoIndex.build(root)
    assert index.files == {}
    assert len(index.warnings) == 2


def test_circular_imports_do_not_loop(tmp_path):
    write(tmp_path, "left.py", "from right import calculate\ndef test(): return calculate()")
    write(tmp_path, "right.py", "from left import calculate")
    index = RepoIndex.build(tmp_path)
    assert len(index.imports) == 2
    assert index.calls == []


def test_invalid_encoding_and_empty_directory(tmp_path):
    index = RepoIndex.build(tmp_path)
    assert index.repo_map() == ""
    assert not index.symbols
    (tmp_path / "bad.py").write_bytes(b"\xff\xfe")
    assert RepoIndex.build(tmp_path).warnings == ["bad.py: UnicodeDecodeError"]


def test_redefinitions_have_distinct_ids(tmp_path):
    write(
        tmp_path,
        "module.py",
        "def value(): return 1\ndef value(): return 2\ndef f(): return value()",
    )
    index = RepoIndex.build(tmp_path)
    assert [s.id for s in index.symbols] == ["module.py:value", "module.py:value@2", "module.py:f"]
    assert index.calls[0].target == "module.py:value@2"
    assert [ref["line"] for ref in index.refs("value")] == [1, 2, 3]
    assert [ref["line"] for ref in index.refs("module.py:value")] == [1]
