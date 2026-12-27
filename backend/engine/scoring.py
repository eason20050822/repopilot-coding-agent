"""v2 ranks structural evidence, diagnostics and local lexical overlap."""

from __future__ import annotations

import ast
import re

from .context import Slice
from .operators import Edit

# Issue vocabulary is intentionally shared by whole families of operations.
# No test names, project names, solution snippets or fixture identifiers.
_HINTS = {
    "ceil-div": r"partial|chunk|round up|ceil|page|batch",
    "range-end": r"last|final|inclusive|endpoint",
    "slice-end": r"last|final|inclusive|endpoint",
    "method": r"regex|caseless|unicode|suffix|scheme|separator|delimiter|extra character|port\b",
    "split-once": r"colon|scheme|field value|separator|delimiter|unpack",
    "preserve-falsy": r"zero|empty|false|blank|missing|unset",
    "presence": r"zero|empty|false|missing|optional|null",
    "boolean": r"require|optional|either|both|at least",
    "builtin": r"\bany\b|every|one of|at least one|all of",
    "boundary": r"exact|expiry|expire|inclusive|threshold|minimum|maximum|limit",
    "tie-order": r"same|tie|simultaneous|equal|overlap|immediately",
}

_IGNORE = set(
    "def self none if return is not true false for the from in to and or with of as by".split()
)


def _words(text: str) -> set[str]:
    return set(re.findall("[a-z][a-z0-9]+", text.casefold())) - _IGNORE


def score(edit: Edit, snippet: Slice, source: str, issue: str, evidence: str, rank: int) -> int:
    rule = edit.rule
    code = ast.unparse(edit.node)
    value = edit.score - rank
    prompt = issue.casefold()
    hints = _HINTS.get(rule)
    if hints and re.search(hints, prompt):
        value += 5
    terms = _words(code)
    value += min(3, len(terms & _words(issue)))
    value += min(6, 2 * len(terms & _words(evidence)))
    line = snippet.start + edit.node.lineno - 1
    if f"{snippet.path}:{line}" in evidence.split():
        value += 13
    if rule in {"boundary", "predicate", "negation", "boolean"}:
        # A nearby exception usually denotes validation, not the happy path.
        rows = source.splitlines()
        if (
            edit.node.lineno < len(rows)
            and rows[edit.node.lineno].lstrip().startswith("raise ")
            and not re.search(r"invalid|unexpected|malformed|reject|negative", prompt)
        ):
            value -= 8
    if rule == "method":
        if edit.replacement.endswith((".append", ".extend")) and not re.search(
            r"nested|flatten|element|character list", prompt
        ):
            value -= 9
        if edit.replacement.endswith(".fullmatch") and re.search(
            r"valid|trailing|strict|whole|entire|format", prompt
        ):
            value += 8
        if edit.replacement.endswith(".casefold") and re.search(
            r"unicode|caseless|german|multilingual", prompt
        ):
            value += 10
        if edit.replacement.endswith(".rsplit") and re.search(r"last|right|port|suffix", prompt):
            value += 4
    if rule == "builtin":
        if code in {"all", "any"}:
            value += 6
        elif code == "int" and not re.search("decimal|fraction|float", prompt):
            value -= 8
    if rule == "range-end" and ".count(" in code:
        value -= 6
    if rule == "missing-key" and ".get(" in code:
        # get(k) and get(k, None) are equivalent for dict; never spend a retry on it.
        value -= 30
    return value
