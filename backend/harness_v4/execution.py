"""Evaluate one answer against a fresh snapshot. No benchmark identifiers in this layer."""

from __future__ import annotations

import re
from pathlib import Path

from backend.sandbox import TestResult, Workspace
from backend.sandbox.collection import production, test_file_patterns
from backend.sandbox.patch import PatchError, apply_diff

from .edits import inventory, render, sha

SECONDS = 30


def production_files(root: Path) -> dict[str, str]:
    """Only called on a bounded Workspace copy with no links or hardlinks."""
    patterns = test_file_patterns(root)
    files = {}
    for p in sorted(root.rglob("*.py")):
        relative = p.relative_to(root)
        name = relative.as_posix()
        if not production(name) or any(relative.match(pattern) for pattern in patterns):
            continue
        files[name] = p.read_text(encoding="utf-8-sig")
    inventory(files)
    return files


def check(test: TestResult) -> dict:
    """Preserve runtime failure evidence, but strip machine paths, headers and addresses."""
    out = test.output
    start = re.search(r"(?m)^=+ (?:FAILURES|ERRORS) =+$", out)
    tail = out[start.end() :] if start else out[-2000:] if test.returncode else ""
    tail = re.sub(
        r"(?i)(?:[a-z]:[\\/]|/(?:home|users|tmp|opt|usr)/)[^\n]*?[\\/](?=[^/\\\s]+\.py)",
        "<local>/",
        tail,
    )
    tail = re.sub(r"(?mi)^(?:rootdir|configfile|platform|cachedir|plugins):?.*$", "", tail)
    tail = re.sub(r"0x[0-9a-fA-F]{7,}", "0x…", tail)
    return {
        "passed": sorted(test.passed),
        "failed": sorted(test.failed),
        "skipped": sorted(test.skipped),
        "returncode": test.returncode,
        "timed_out": test.timed_out,
        "duration_ms": test.duration_ms,
        "diagnostic": tail.strip(),
    }


def valid_base(base: dict) -> None:
    if (
        not base["failed"]
        or base["returncode"] != 1
        or base["timed_out"]
        or not all("::" in name for name in [*base["failed"], *base["passed"]])
    ):
        raise RuntimeError("Expected a reproducible failing baseline")


def verdict(base: dict, result: dict) -> dict:
    """Require exactly the active baseline set and the identical upstream skip list."""
    before = set(base["passed"])
    broken = set(base["failed"])
    observed = set(result["passed"])
    return {
        "fixed": sorted(observed & broken),
        "regressions": sorted(before - observed),
        "passed": (
            not result["timed_out"]
            and result["returncode"] == 0
            and not result["failed"]
            and observed == before | broken
            and result["skipped"] == base["skipped"]
        ),
    }


def run_proposal(
    ws: Workspace, row: dict, proposal: dict, review: str, earlier: list[dict]
) -> dict:
    files = row["files"]
    if production_files(ws.root) != files:
        raise RuntimeError("Production snapshot changed")
    digest = proposal["sha256"]
    duplicate = bool(digest) and any(t["proposal"]["sha256"] == digest for t in earlier)
    info = {
        "review": review,
        "applied": False,
        "compiled": False,
        "rolled_back": False,
        "passed": False,
        "duplicate": duplicate,
        "fixed": [],
        "regressions": [],
        "test": None,
        "error": "",
    }
    if proposal["reason"]:
        if review != "blocked":
            raise ValueError("Cannot override deterministic preflight")
        return info
    if review == "denied":
        return {**info, "error": "Safety review rejected this edit"}
    if review != "approved" or not digest or sha(proposal["diff"]) != digest:
        raise ValueError("Review the exact proposal before applying it")
    outputs = render(files, proposal["edits"])
    try:
        receipt = apply_diff(ws.root, proposal["diff"])
    except PatchError as exc:
        return {**info, "error": f"Patch rejected: {str(exc)[:160]}"}
    info["applied"] = True
    try:
        if production_files(ws.root) != {**files, **outputs}:
            raise RuntimeError("Applied bytes differ from reviewed content")
        for path in receipt.paths:
            compile(ws.resolve(path).read_bytes(), path, "exec", dont_inherit=True)
        info["compiled"] = True
        result = check(ws.run_pytest(timeout=SECONDS))
        info.update(test=result, **verdict(row["baseline"], result))
    except SyntaxError as exc:
        info["error"] = exc.msg
    finally:
        if not info["passed"]:
            receipt.rollback()
            if production_files(ws.root) != files:
                raise RuntimeError("Failed to restore source snapshot")
            info["rolled_back"] = True
    return info
