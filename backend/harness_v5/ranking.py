"""Invariant-first scheduling and a reproducible, online best-of-three leaderboard."""

from __future__ import annotations

from collections import defaultdict


def schedule(baseline: dict, hits: dict, proposal: dict) -> dict:
    """Cover newly edited symbols first, then maximize hits on edited locations."""
    targets = defaultdict(set)
    for edit in proposal["edits"]:
        for piece in edit["pieces"]:
            targets[edit["symbol"]].update(range(piece["line"], piece["end"] + 1))
    if not targets:
        raise ValueError("Cannot schedule an empty change")
    good = sorted(baseline["passed"])
    overlap = {k: set(targets) & hits.get(k, {}).keys() for k in good}
    pool = [k for k in good if overlap[k]]
    chosen = []
    covered = set()
    while pool and len(chosen) < 2:

        def priority(k):
            changed = sum(len(targets[t].intersection(hits[k][t])) for t in overlap[k])
            return len(overlap[k] - covered), changed, len(overlap[k])

        name = max(pool, key=priority)
        pool.remove(name)
        chosen.append(name)
        covered.update(overlap[name])
    # Even in a cold function / a failed trace we can check one baseline control.
    return {"old": chosen or good[:1], "broken": sorted(baseline["failed"])}


def standing(turn: dict, index: int) -> dict:
    """Evidence is explicit. No unseen control counts as a confirmed pass."""
    test, probe = turn["test"], turn["probe"]
    losses, fixed, evidence, risk = [], [], "blocked", 3
    if test is not None:
        losses, fixed = turn["regressions"], turn["fixed"]
        evidence = "full"
        if test["timed_out"] or test["returncode"] not in (0, 1):
            risk = 2
        else:
            risk = int(bool(losses))
    elif probe:
        evidence = "subset"
        if probe["valid"]:
            losses, fixed = probe["lost"], probe["fixed"]
            risk = int(bool(losses))
        else:
            risk = 2
    return {
        "turn": index,
        "evidence": evidence,
        "risk": risk,
        "lost": len(losses),
        "fixed": len(fixed),
        "nodes": turn["proposal"]["cost"],
    }


def rank(turns: list[dict]) -> list[dict]:
    """Lower risk, fewer regressions, more restored failures, less churn, then earlier."""
    board = [standing(t, i) for i, t in enumerate(turns, 1)]
    return sorted(board, key=lambda r: (r["risk"], r["lost"], -r["fixed"], r["nodes"], r["turn"]))


def decision(turns: list[dict]) -> str:
    """Consider only the incoming candidate against all previous evidence."""
    current = turns[-1]
    probe = current["probe"]
    if not probe:
        return "blocked"
    if not probe["valid"]:
        return "inconclusive"
    if probe["lost"]:
        return "lost_control"
    if not probe["fixed"]:
        return "no_improvement"
    if rank(turns)[0]["turn"] != len(turns):
        return "outscored"
    return "full"
