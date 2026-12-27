"""Lightweight lexical links between issue concepts and executable constructs."""

from __future__ import annotations

import re

# Only influence retrieval. The synthesizer still has to prove a structural match.
_FEATURES = {
    "edge": r"(?<![<>])[<>]=?(?![<>])|\brange\(",
    "last": r"\brange\(|\[[^]\n]*:[^]\n]*\]|\b(?:r?split|r?find)\(",
    "missing": r"\bor\b|\.get\(|\bNone\b|\bsetdefault\(",
    "order": r"\bsorted\(|\.sort\(|\bas_completed\(|\bheap\w+\(",
    "concurrent": r"\bawait\b|\basync with\b|\b(?:acquire|release)\(",
    "literal": r"\b(?:escape|compile|fullmatch|finditer|sub)\(",
    "text": r"\.(?:lower|upper|casefold|strip|normalize|decode|encode)\(",
    "identity": r"\b(?:copy|deepcopy|clear|update|fromkeys)\(",
    "round": r"//|(?<!/)/(?!/)|\b(?:round|ceil|floor|float|int|Decimal)\(",
    "stream": r"\byield\b|\b(?:read|readline|decode|encode)\(",
    "any": r"\b(?:all|any)\(",
    "all": r"\b(?:all|any)\(",
    "time": r"\.(?:seconds|days|total_seconds|timestamp|astimezone)\b",
    "duplicate": r"\b(?:set|fromkeys|add|setdefault|pop)\(",
    "atomic": r"\b(?:raise|try|except|finally|with)\b",
}
_EXCEPTIONS = {
    "UnicodeDecodeError": r"\.decode\(",
    "UnicodeEncodeError": r"\.encode\(",
    "ZeroDivisionError": r"/|%",
    "IndexError": r"\[[^]\n]+\]",
    "KeyError": r"\[[^]\n]+\]|\.(?:pop|remove)\(",
    "AttributeError": r"\.\w+",
}


def relevance(body: str, matches: set[str], trace: str) -> float:
    """Cap influence so a lexical cue cannot override an unexecuted path."""
    executable = "\n".join(row.partition("#")[0] for row in body.splitlines()[1:])
    hits = sum(
        1 for key, pattern in _FEATURES.items() if key in matches and re.search(pattern, executable)
    )
    error = any(
        name in trace and re.search(pattern, executable) for name, pattern in _EXCEPTIONS.items()
    )
    return min(0.95, 0.46 * hits + 0.72 * error)
