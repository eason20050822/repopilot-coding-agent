"""Fixed allocation, input separation and post-experiment outcome definitions."""

from __future__ import annotations

from backend.harness_v4.edits import sha
from backend.harness_v4.edits import translate as line_edit
from backend.harness_v4.execution import verdict
from backend.harness_v4.protocol import ROUNDS
from backend.harness_v5 import card, protocol
from backend.harness_v5.edits import translate as symbol_edit

from .v4_harness import inputs_for

ARMS = {"projects": ("v4", "trace"), "quixbugs": ("v4", "ast", "trace")}


def done(turns: list[dict]) -> bool:
    if len(turns) > ROUNDS or any(t["passed"] for t in turns[:-1]):
        raise ValueError("Extra draw after success or exhaustion")
    return len(turns) == ROUNDS or bool(turns and turns[-1]["passed"])


def slots(group: str, names, wave: int):
    if type(wave) is not int or wave not in range(1, ROUNDS + 1):
        raise ValueError("Wave out of budget")
    arms = ARMS[group]
    for offset, name in enumerate(names):
        start = (offset + wave - 1) % len(arms)
        for arm in arms[start:] + arms[:start]:
            yield name, arm


def active(group: str, rows: dict, wave: int) -> list[tuple[str, str]]:
    """Rotated order is independent of content and outcomes except first-success stopping."""
    eligible = []
    for name, arm in slots(group, rows, wave):
        row = rows[name]
        if set(row["arms"]) != set(ARMS[group]):
            raise ValueError("Missing paired arm")
        turns = row["arms"][arm]["turns"]
        if not done(turns):
            if len(turns) < wave - 1:
                raise ValueError("Complete the previous wave in all arms first")
            if len(turns) == wave - 1:
                eligible.append((name, arm))
    return eligible


def key(name: str, arm: str) -> str:
    return f"{name}--{arm}"


def base_view(row: dict, arm: str) -> dict:
    return {k: row[k] for k in ("issue", "files", "baseline")} | {
        "turns": row["arms"][arm]["turns"]
    }


def prompts(rows: dict, queue: list[tuple[str, str]]) -> dict:
    """All variant-specific evidence is whitelisted. No cross-arm response sharing."""
    lines = {name: base_view(rows[name], "v4") for name, arm in queue if arm == "v4"}
    previous = inputs_for(lines)
    batch = {}
    for name, arm in queue:
        row = rows[name]
        if arm == "v4":
            batch[key(name, arm)] = previous[name]
            continue
        if arm not in ("ast", "trace"):
            raise ValueError("Unknown variant")
        context = None
        if arm == "trace":
            card.verify(row["focus"], row["card"])
            context = row["card"]["text"]
        batch[key(name, arm)] = protocol.request(
            row["issue"], row["files"], row["baseline"], row["arms"][arm]["turns"], context
        )
    return batch


def convert(arm: str, reply: str, files: dict) -> dict:
    if arm not in ("v4", "ast", "trace"):
        raise ValueError("Unknown variant")
    return (line_edit if arm == "v4" else symbol_edit)(reply, files)


def outcomes(row: dict, arm: str) -> dict:
    """Blind full remeasurement for every compiled v5 candidate, regardless of screening."""
    variant = row["arms"][arm]
    attempts, audits = variant["turns"], variant["shadow"]
    if not done(attempts) or not audits or len(audits) != len(attempts):
        raise ValueError("Cannot count an incomplete arm")
    compiled = losses = 0
    for turn, audit in zip(attempts, audits, strict=True):
        if turn["compiled"] != (audit is not None):
            raise ValueError("Missing or extraneous shadow result")
        if audit is None:
            continue
        p = turn["proposal"]
        if not p["diff"] or p["sha256"] != audit["sha256"] or p["sha256"] != sha(p["diff"]):
            raise ValueError("Audit diff mismatch")
        result = verdict(row["baseline"], audit["test"])
        if any(audit[k] != v for k, v in result.items()):
            raise ValueError("Invalid shadow verdict")
        compiled += 1
        losses += int(bool(result["regressions"]))
    return {"passed": attempts[-1]["passed"], "compiled": compiled, "losses": losses}
