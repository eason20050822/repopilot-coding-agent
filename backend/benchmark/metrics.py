"""Recompute every aggregate from public per-attempt records."""

from __future__ import annotations

from statistics import fmean

from backend.graph.types import STRATEGIES, Report


def aggregate(reports: list[Report]) -> dict:
    total = len(reports)
    if not total:
        raise ValueError("Empty benchmark")
    attempts = [a for report in reports for a in report.attempts]
    first = sum(any(a.passed and a.number == 1 for a in report.attempts) for report in reports)
    solved = sum(any(a.passed and a.number <= 3 for a in report.attempts) for report in reports)
    regressions = sum(any(a.regressions for a in report.attempts) for report in reports)
    savings = [1 - r.context_tokens / r.full_tokens for r in reports if r.full_tokens]
    return {
        "total": total,
        "solved_first": first,
        "solved": solved,
        "proposed": len(attempts),
        "regressions": regressions,
        "pass1": round(100 * first / total, 2),
        "pass3": round(100 * solved / total, 2),
        "regression_rate": round(100 * regressions / total, 2),
        "avg_attempts": round(len(attempts) / total, 3),
        "syntax_rate": round(100 * sum(a.syntax_ok for a in attempts) / max(1, len(attempts)), 2),
        "token_saving": round(100 * fmean(savings), 2) if savings else 0,
    }


def summarize(runs: dict[str, dict[str, dict]]) -> dict:
    return {
        s: aggregate([Report.model_validate(case[s]) for case in runs.values()]) for s in STRATEGIES
    }
