"""BM25 over compact symbol documents with explicit one-hop propagation."""

from __future__ import annotations

import math
import re
from collections import Counter

from .analysis import Edge, Symbol

_WORD = re.compile(r"[^\W_]+(?:_[^\W_]+)*")
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|_+")


def _tokens(text: str) -> list[str]:
    terms = []
    for word in _WORD.findall(text):
        terms.append(word.casefold())
        parts = _CAMEL.split(word)
        if len(parts) > 1:
            terms.extend(p.casefold() for p in parts if p)
    return terms


def _bm25(documents: dict[str, Counter], query: set[str]) -> dict[str, float]:
    """Robertson's length normalization and a non-negative IDF."""
    n = len(documents)
    lengths = {uid: sum(terms.values()) for uid, terms in documents.items()}
    avg = sum(lengths.values()) / n or 1
    frequency = Counter(term for doc in documents.values() for term in query.intersection(doc))
    k1, b = 1.5, 0.75
    idf = {t: math.log1p((n - df + 0.5) / (df + 0.5)) for t, df in frequency.items()}
    scores = {}
    for uid, doc in documents.items():
        k = k1 * (1 - b + b * lengths[uid] / avg)
        scores[uid] = sum(
            idf[t] * doc[t] * (k1 + 1) / (doc[t] + k) for t in sorted(query.intersection(doc))
        )
    return scores


def rank(
    symbols: list[Symbol],
    files: dict[str, str],
    calls: list[Edge],
    query: str,
    version: str,
) -> list[Symbol]:
    if version not in ("v1", "v2", "v3"):
        raise ValueError("Unknown ranking version")
    if not symbols:
        return []
    words = {word.casefold() for word in _WORD.findall(query)}
    lines = {path: text.split("\n") for path, text in files.items()}
    documents = {}
    for sym in symbols:
        # Avoid ranking a whole class above all its methods solely for size.
        end = sym.start if sym.kind == "class" else min(sym.end, sym.start + 120)
        body = "\n".join(lines[sym.path][sym.start - 1 : end])
        documents[sym.id] = Counter(_tokens(f"{sym.path} {sym.qualname} {body}"))
    scores = _bm25(documents, set(_tokens(query)))
    for sym in symbols:
        if sym.name.casefold() in words:
            scores[sym.id] += 8.0
    if version in {"v2", "v3"}:
        frames = re.findall(r"([\w./-]+\.py):(\d{1,8})\b", query)
        for sym in symbols:
            if sym.kind == "class":
                scores[sym.id] *= 0.25
            elif sym.name in {"__init__", "__post_init__", "__repr__"}:
                scores[sym.id] *= 0.35
            # A leaf frame is stronger evidence than a matching wrapper name.
            for depth, (path, line) in enumerate(reversed(frames)):
                if sym.path == path and sym.start <= int(line) <= sym.end:
                    scores[sym.id] += 18 / (depth + 1)
                    break
    # Read only from the original scores, so no score propagates twice.
    bonus: dict[str, float] = {}
    for edge in calls:
        for a, b in ((edge.source, edge.target), (edge.target, edge.source)):
            if a != b and a in scores and b in scores:
                decay = 0.30
                if version in {"v2", "v3"}:
                    decay = 0.52 if a == edge.source else 0.19
                bonus[b] = max(bonus.get(b, 0.0), decay * scores[a])
    return sorted(
        symbols,
        key=lambda s: (-(scores[s.id] + bonus.get(s.id, 0)), s.path, s.start, s.id),
    )
