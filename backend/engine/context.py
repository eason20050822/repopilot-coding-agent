"""Select the text available to patch synthesis without passing the acceptance suite."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from backend.graph.types import Strategy, Version
from backend.indexer import RepoIndex

# One token per word or punctuation mark, splitting CJK and long identifiers.
# A consistent proxy for code volume, not a vendor tokenizer or a billing figure.
_PIECE = re.compile(r"[a-zA-Z_0-9]{1,8}|[^\s]")


def estimate_tokens(text: str) -> int:
    return sum(1 for _ in _PIECE.finditer(text))


def production(path: str) -> bool:
    p = PurePosixPath(path.lower())
    return not (
        {"test", "tests"} & set(p.parts)
        or p.name.startswith("test_")
        or p.name.endswith(("_test.py", "_tests.py"))
        or p.name in {"test.py", "tests.py", "conftest.py"}
    )


@dataclass(frozen=True)
class Slice:
    path: str
    start: int
    name: str
    text: str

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


def select_context(
    index: RepoIndex, issue: str, strategy: Strategy, version: Version, trace: str = ""
) -> Context:
    files = {k: v for k, v in index.files.items() if production(k)}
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

    ranked = index.search(f"{issue} {trace}", limit=32, version=version)
    snippets: list[Slice] = []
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
        snippets.append(Slice(symbol.path, symbol.start, symbol.qualname, source))
        if len(snippets) == 3:
            break
    if not snippets:
        path = sorted(files)[0]
        snippets.append(Slice(path, 1, "", files[path][:12000]))
    # Keep only the retrieved part of the map in the model's context.
    mini_map = "\n".join(s.key for s in snippets)
    return Context(tuple(snippets), full, mini_map)
