"""Select the text available to patch synthesis without passing the acceptance suite."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from backend.graph.types import Strategy, Version
from backend.indexer import RepoIndex
from backend.indexer.ranking import rank
from backend.sandbox.collection import production as production
from backend.sandbox.runner import Spectrum

from .v3.effects import compensations
from .v3.evidence import Fact, module_facts, prioritize, visible

# One token per word or punctuation mark, splitting CJK and long identifiers.
# A consistent proxy for code volume, not a vendor tokenizer or a billing figure.
_PIECE = re.compile(r"[a-zA-Z_0-9]{1,8}|[^\s]")


def estimate_tokens(text: str) -> int:
    return sum(1 for _ in _PIECE.finditer(text))


@dataclass(frozen=True)
class Slice:
    path: str
    start: int
    name: str
    text: str
    fields: tuple[str, ...] = ()
    facts: tuple[Fact, ...] = ()
    # Baseline observations are runtime diagnostics, not extra code context.
    hits: tuple[tuple[int, int, int], ...] = ()
    failed_count: int = 0

    @property
    def key(self) -> str:
        return f"{self.path}:{self.name}"


@dataclass(frozen=True)
class Context:
    snippets: tuple[Slice, ...]
    full_tokens: int
    repo_map: str = ""

    @property
    def text(self) -> str:
        blocks = [self.repo_map] if self.repo_map else []
        for s in self.snippets:
            blocks.append(f"# {s.path}:{s.start}\n{s.text}")
        return "\n".join(blocks)

    @property
    def tokens(self) -> int:
        return estimate_tokens(self.text)


def _fields(source: str, class_name: str) -> tuple[str, ...]:
    """Fetch declared field names only, and charge them to the context budget."""
    try:
        module = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return ()
    for node in module.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return tuple(
                stmt.target.id
                for stmt in node.body
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name)
            )[:20]
    return ()


def select_context(
    index: RepoIndex,
    issue: str,
    strategy: Strategy,
    version: Version,
    trace: str = "",
    *,
    visited: tuple[str, ...] = (),
    focus: str = "",
    spectrum: Spectrum | None = None,
    failed_count: int = 0,
) -> Context:
    files = {k: v for k, v in index.candidate_files.items() if production(k)}
    full = estimate_tokens("\n".join(f"# {k}:1\n{v}" for k, v in files.items()))
    if not files:
        return Context((), full)
    if strategy == "Baseline-SingleFile":
        # A lexical file picker sees filenames and raw text but no graph or pytest.
        tokens = set(re.findall(r"\b[a-z_]\w{3,}\b", issue.lower()))

        def relevance(path: str) -> int:
            words = set(re.findall(r"\w+", files[path].lower()))
            return len(tokens & words) + 3 * int(PurePosixPath(path).stem.lower() in tokens)

        path = max(sorted(files), key=relevance)
        return Context((Slice(path, 1, "", files[path][:12000]),), full)

    query = f"{issue} {trace}"
    if version == "v1":
        ranked = index.search(query, limit=32, version=version)
    else:
        # Filter before computing IDF, average length and graph propagation.
        eligible = [s for s in index.symbols if s.path in files and s.kind != "class"]
        ranked = rank(eligible, files, index.calls, query, version)
        if version == "v3":
            ranked = prioritize(
                ranked, spectrum or {}, failed_count, visited, focus, files, issue, trace
            )
        ranked = ranked[:32]
        if visited and version == "v2":
            # Keep one slot for an alternative edit to the last target. Use the
            # others to explore a previously unseen callee, then a fresh BM25 hit.
            reached = {edge.target for edge in index.calls if edge.source in visited}

            def priority(symbol):
                if symbol.id == focus:
                    return 0
                if symbol.id in visited:
                    return 3
                return 1 if symbol.id in reached else 2

            ranked.sort(key=priority)
    snippets: list[Slice] = []
    facts_by_path = {}
    effects_by_path = {}
    seen: set[tuple[str, int]] = set()
    for symbol in ranked:
        if symbol.path not in files or symbol.kind == "class":
            continue
        key = (symbol.path, symbol.start)
        if key in seen:
            continue
        seen.add(key)
        lines = files[symbol.path].splitlines(keepends=True)
        source = "".join(lines[symbol.start - 1 : symbol.end])
        if len(source) > 5500:
            continue
        fields = ()
        if version != "v1" and "." in symbol.qualname and "return (" in source:
            fields = _fields(files[symbol.path], symbol.qualname.split(".")[0])
        facts = ()
        hits = ()
        if version == "v3":
            if symbol.path not in facts_by_path:
                facts_by_path[symbol.path] = module_facts(files[symbol.path])
            facts = visible(facts_by_path[symbol.path], symbol.qualname, source)
            facts += tuple(compensations(symbol.id, index.calls, files, effects_by_path))[:12]
            if spectrum:
                counts = spectrum.get(symbol.path, {})
                hits = tuple(
                    (row, *counts[row])
                    for row in range(symbol.start, symbol.end + 1)
                    if row in counts
                )
        snippets.append(
            Slice(
                symbol.path,
                symbol.start,
                symbol.qualname,
                source,
                fields,
                facts,
                hits,
                failed_count if version == "v3" and spectrum else 0,
            )
        )
        if len(snippets) == 3:
            break
    if not snippets:
        path = sorted(files)[0]
        snippets.append(Slice(path, 1, "", files[path][:12000]))
    # Keep only the retrieved part of the map in the model's context.
    mini_map = "\n".join(s.key for s in snippets)
    if version in {"v2", "v3"}:
        # Paths and function names are already in the snippet headers/bodies.
        # Spend the remaining space on the relationships between selected nodes.
        keys = {s.key for s in snippets}
        links = [
            f"{e.source.split(':')[-1]} → {e.target.split(':')[-1]}"
            for e in index.calls
            if e.source in keys and e.target in keys
        ]
        links += [f"{s.name.split('.')[0]}: {', '.join(s.fields)}" for s in snippets if s.fields]
        mini_map = "\n".join(dict.fromkeys(links))[:600]
        if version == "v3":
            support = [f"{s.name} {' '.join(map(repr, s.facts))}" for s in snippets if s.facts]
            mini_map = "\n".join(filter(None, [mini_map, *support]))
    return Context(tuple(snippets), full, mini_map)
