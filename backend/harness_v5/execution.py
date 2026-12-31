"""Only approved, exactly reproduced AST edits can reach an execution sandbox."""

from __future__ import annotations

from contextlib import contextmanager

from backend.harness_v4.edits import sha
from backend.harness_v4.execution import SECONDS, check, production_files, verdict
from backend.sandbox import Workspace
from backend.sandbox.patch import PatchError, apply_diff

from .edits import outputs_for, translate
from .ranking import decision, rank, schedule
from .sandbox import probe


def _verify(ws: Workspace, files: dict, reply: str, proposal: dict, review: str) -> None:
    if production_files(ws.root) != files:
        raise RuntimeError("Production snapshot changed")
    if proposal != translate(reply, files):
        raise ValueError("Proposed AST edits do not reproduce from the original reply")
    if proposal["reason"]:
        if review != "blocked":
            raise ValueError("Cannot override deterministic preflight")
    elif (
        review not in {"approved", "denied"}
        or not proposal["diff"]
        or proposal["sha256"] != sha(proposal["diff"])
    ):
        raise ValueError("Review the exact diff before execution")


@contextmanager
def _patched(ws: Workspace, files: dict, proposal: dict):
    expected = {**files, **outputs_for(files, proposal["diff"])}
    receipt = apply_diff(ws.root, proposal["diff"])
    try:
        if production_files(ws.root) != expected:
            raise RuntimeError("Applied code differs from the reviewed AST edit")
        for path in receipt.paths:
            compile(ws.resolve(path).read_bytes(), path, "exec", dont_inherit=True)
        yield
    finally:
        # Even a winning candidate is evidence only. Never retain a mutated study tree.
        receipt.rollback()
        if production_files(ws.root) != files:
            raise RuntimeError("Snapshot did not roll back exactly")


def evaluate(
    ws: Workspace,
    files: dict,
    baseline: dict,
    hits: dict,
    reply: str,
    proposal: dict,
    review: str,
    earlier: list[dict],
) -> dict:
    _verify(ws, files, reply, proposal, review)
    digest = proposal["sha256"]
    turn = {
        "reply": reply,
        "proposal": proposal,
        "review": review,
        "applied": False,
        "compiled": False,
        "rolled_back": False,
        "duplicate": bool(digest) and any(t["proposal"]["sha256"] == digest for t in earlier),
        "error": "",
        "probe": None,
        "decision": "blocked",
        "test": None,
        "fixed": [],
        "regressions": [],
        "passed": False,
    }
    candidates = [*earlier, turn]
    if review == "approved":
        try:
            with _patched(ws, files, proposal):
                turn.update(applied=True, compiled=True)
                plan = schedule(baseline, hits, proposal)
                turn["probe"] = probe(ws, baseline, plan)
                turn["decision"] = decision(candidates)
                if turn["decision"] == "full":
                    test = check(ws.run_pytest(timeout=SECONDS))
                    turn.update(test=test, **verdict(baseline, test))
            turn["rolled_back"] = True
        except PatchError as exc:
            if turn["applied"]:
                raise
            turn["error"] = f"Patch rejected: {str(exc)[:160]}"
    elif review == "denied":
        turn["error"] = "Safety review rejected this edit"
    turn["board"] = rank(candidates)
    return turn


def shadow(ws: Workspace, files: dict, baseline: dict, turn: dict) -> dict:
    """Separate full-suite measurement after all inference. Never available to ranking."""
    if not turn["compiled"] or turn["review"] != "approved":
        raise ValueError("Shadow requires a compiled, reviewed patch")
    _verify(ws, files, turn["reply"], turn["proposal"], turn["review"])
    with _patched(ws, files, turn["proposal"]):
        test = check(ws.run_pytest(timeout=SECONDS))
    return {"test": test, **verdict(baseline, test)}
