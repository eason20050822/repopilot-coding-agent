"""Project-local failure evidence. Only pytest diagnostics, never test files."""

from __future__ import annotations

import json
import re

_SECTION = re.compile(r"(?m)^_{3,} (.+?) _{3,}\s*$")
_ERROR = re.compile(r"^E\s+(.+)")
_SUMMARY = re.compile(r"(?m)^FAILED\s+([^\n]+?)(?: - (.*))?$")


def _short(line: str, size: int) -> str:
    # Whitespace inside reprs and assertions can be the observed difference.
    line = line.strip()
    return line if len(line) <= size else line[: size - 3] + "..."


def short_name(node: str) -> str:
    return _short(node.rsplit("::", 1)[-1], 92)


def _facts(part: str) -> list[str]:
    assertion, errors, values = "", [], []
    for line in part.splitlines():
        if re.match(r"^>?\s+assert\s+", line):
            assertion = _short(line.lstrip("> "), 175)
        if error := _ERROR.match(line):
            msg = error[1].strip()
            if msg.startswith("+"):
                values.append(_short(msg, 155))
            elif msg.startswith(("assert ", "AssertionError", "Failed:", "Error:")) or re.match(
                r"[\w.]+(?:Error|Exception|Warning|Timeout):", msg
            ):
                errors.append(_short(msg, 180))
            elif msg.startswith(("-", "?", "At index ", "Left ", "Right ", "Full diff")):
                values.append(_short(msg, 155))
            elif msg and not errors:
                errors.append(_short(msg, 180))
    return list(dict.fromkeys(s for s in [assertion, *errors[:2], *values[:2]] if s))


def compress(check: dict, regressions: list[str] | None = None, budget: int = 1200) -> str:
    """Keep the expression, comparison and bound values; prioritize new failures."""
    parts = _SECTION.split(check["diagnostic"])
    cases = {}
    for name, body in zip(parts[1::2], parts[2::2], strict=True):
        cases[short_name(name)] = _facts(body)
    for name, detail in _SUMMARY.findall(check["diagnostic"]):
        if detail:
            cases.setdefault(short_name(name), [_short(detail, 180)])
    ordered = list(dict.fromkeys(short_name(s) for s in (regressions or []) + check["failed"]))
    out = []
    if check["timed_out"]:
        out.append("pytest hit the timeout; check termination and progress.")
    for name in ordered[:3]:
        rows = cases.get(name, [])
        if not rows:
            rows = next((facts for k, facts in cases.items() if k.endswith("." + name)), [])
        out.append("\n".join([name, *rows])[:480])
    if not cases and check["failed"]:
        out.extend(_facts(check["diagnostic"])[:3])
    return "\n".join(out)[:budget]


def retry(turn: dict) -> str:
    proposal = turn["proposal"]
    if proposal["reason"]:
        state = f"Preflight rejected ({proposal['reason']}): {proposal['detail']}"
    elif not turn["applied"]:
        state = "Not applied: " + turn["error"]
    elif not turn["compiled"]:
        state = "Reverted before pytest: " + turn["error"]
    else:
        test = turn["test"]
        new_failures = turn["regressions"]
        state = f"Reverted: {len(test['failed'])} still failing."
        if new_failures:
            lost = ", ".join(short_name(s) for s in new_failures[:3])
            state += " Previously passing checks lost: " + lost
        if turn["fixed"]:
            state += " Preserve the improvement on " + ", ".join(
                short_name(s) for s in turn["fixed"][:2]
            )
        state += "\n" + compress(test, new_failures, budget=600)
    if turn["duplicate"]:
        state += "\nThis repeated an earlier patch."
    changes = [
        f"{e['start']}..{e['end']} -> " + json.dumps(e["new_lines"], ensure_ascii=False)
        for e in proposal["edits"]
    ]
    return state[:800] + "\n" + ("\n".join(changes) or turn["reply"][:240])[:420]
