"""Rank typed repair templates and emit only a minimal unified diff."""

from __future__ import annotations

import ast
import textwrap
from collections.abc import Collection, Iterator

from backend.indexer import RepoIndex
from backend.sandbox.patch import make_diff

from .context import Context, Slice
from .operators import Edit, edits
from .remote import Proposal
from .scoring import score
from .semantic import semantic_edits, signatures


def _splice(original: str, snippet: Slice, source: str, edit: Edit) -> str:
    """AST columns are UTF-8 bytes, not Python character indices."""
    span = edit.node
    lines = original.splitlines(keepends=True)
    offsets = source.splitlines(keepends=True)
    first = snippet.start + span.lineno - 2
    last = snippet.start + span.end_lineno - 2
    left_indent = len(lines[first]) - len(offsets[span.lineno - 1])
    right_indent = len(lines[last]) - len(offsets[span.end_lineno - 1])
    prefix = lines[first].encode()[: left_indent + span.col_offset].decode()
    suffix = lines[last].encode()[right_indent + span.end_col_offset :].decode()
    return "".join([*lines[:first], prefix, edit.replacement, suffix, *lines[last + 1 :]])


def _candidates(
    ctx: Context, issue: str, version: str, evidence: str
) -> Iterator[tuple[int, Slice, str, Edit]]:
    parsed: list[tuple[int, Slice, str, ast.Module]] = []
    for rank, snippet in enumerate(ctx.snippets):
        source = textwrap.dedent(snippet.text)
        try:
            tree = ast.parse(source)
        except (ValueError, SyntaxError, RecursionError):
            continue
        parsed.append((rank, snippet, source, tree))
    parameters = signatures([tree for _, _, _, tree in parsed]) if version == "v2" else {}
    for rank, snippet, source, tree in parsed:
        if version == "v1":
            for edit in edits(tree, issue, version):
                yield edit.score - rank * 2, snippet, source, edit
            continue
        for edit in (
            *edits(tree, issue, version),
            *semantic_edits(tree, parameters, snippet.fields, issue),
        ):
            weight = score(edit, snippet, source, issue, evidence, rank)
            if weight > 0:
                yield weight, snippet, source, edit


def synthesize(
    index: RepoIndex,
    ctx: Context,
    issue: str,
    version: str,
    tried: Collection[str],
    *,
    evidence: str = "",
) -> Proposal | None:
    ranked = sorted(_candidates(ctx, issue, version, evidence), key=lambda p: -p[0])
    for _, snippet, source, edit in ranked:
        before = index.files[snippet.path]
        after = _splice(before, snippet, source, edit)
        if before == after:
            continue
        diff = make_diff(snippet.path, before, after)
        if diff and diff not in tried:
            reason = edit.reason
            if version == "v2" and edit.rule == "boundary":
                change = "纳入" if "=" in edit.replacement else "排除"
                reason = f"检查边界取值，将相等时的输入{change}当前条件。"
            return Proposal(diff, edit.rule, snippet.key.rstrip(":"), reason)
    return None
