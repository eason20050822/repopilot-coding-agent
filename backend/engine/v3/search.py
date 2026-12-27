"""Rank local AST plans without running or looking at extra validation tests."""

from __future__ import annotations

import ast
import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from itertools import islice

from backend.sandbox.patch import make_diff

from ..context import Context
from ..operators import edits
from ..remote import Proposal
from ..semantic import semantic_edits, signatures
from .collections import class_state, iteration
from .consistency import consistency
from .evidence import ochiai
from .intent import concepts, words
from .lifetime import lifetime
from .model import Plan, Scope, Unit, one, rewrite
from .ordering import ordering
from .protocols import protocols
from .state import state_keys
from .text import text_edits
from .values import values


@dataclass(frozen=True)
class Observation:
    target: str
    rule: str
    diff: str
    regressed: bool
    improved: bool


@dataclass(frozen=True)
class Ranked:
    score: int
    unit: Unit
    plan: Plan
    counts: tuple[int, int]

    @property
    def target(self) -> str:
        return self.unit.snippet.key.rstrip(":")

    def describe(self) -> dict:
        return {
            "rule": self.plan.rule,
            "target": self.target,
            "line": self.unit.line(self.plan.anchor),
            "sites": len(self.plan.changes),
            "score": self.score,
            "failed_hits": self.counts[0],
            "passed_hits": self.counts[1],
            "reason": self.plan.reason,
        }


def _plans(unit: Unit, intent: set[str], parameters: dict, issue: str) -> Iterator[Plan]:
    for fn in unit.functions:
        if fn in unit.annotations:
            continue
        scope = Scope(unit, fn)
        yield from class_state(scope)
        yield from iteration(scope)
        yield from values(scope, intent)
        yield from text_edits(scope, intent)
        yield from ordering(scope)
        yield from state_keys(scope)
        yield from lifetime(scope, intent)
        yield from consistency(scope, intent)
        yield from protocols(scope, intent)
    for edit in semantic_edits(unit.tree, parameters, unit.snippet.fields, issue):
        if edit.rule == "canonical-key":
            # v3 requires evidence of the transform at other accesses, independent
            # of how the helper was named.
            continue
        yield one(edit.rule, edit.reason, edit.score + 4, edit.node, edit.replacement)
    for edit in edits(unit.tree, issue, "v3"):
        if edit.rule == "preserve-falsy" or (
            edit.rule == "missing-key" and ".get(" in edit.replacement
        ):
            continue
        reason = edit.reason
        if edit.rule == "boundary":
            change = "纳入" if "=" in edit.replacement else "排除"
            reason = f"检验边界，将相等的输入{change}当前条件。"
        yield one(edit.rule, reason, edit.score, edit.node, edit.replacement)


def _weight(unit: Unit, plan: Plan, intent: set[str]) -> int:
    rule = plan.rule
    code = ast.unparse(plan.anchor)
    new = plan.changes[0].text
    weight = plan.prior
    if rule in {"boundary", "boolean", "predicate", "negation"}:
        for up in unit.ancestors(plan.anchor):
            if isinstance(up, ast.If) and any(isinstance(n, ast.Raise) for n in up.body):
                if "invalid" not in intent:
                    weight -= 9
                break
            if isinstance(up, ast.stmt):
                break
    if rule == "boundary":
        weight += 10 if "edge" in intent else 2
    if rule in {"range-end", "slice-end"}:
        weight += 10 if "last" in intent else 0
        if ".count(" in code:
            weight -= 6
    if rule == "ceil-div":
        weight += 12 if "round" in intent else 2
    if rule in {"presence", "coalesce-none", "missing-only"}:
        weight += 12 if "missing" in intent else -4
    if rule == "strict-int":
        weight += 5 if "invalid" in intent else 0
    if rule == "method":
        method = new.split(".")[-1]
        if method in {"extend", "append"}:
            weight += 8 if "flatten" in intent else -10
        if method == "casefold":
            weight += 14 if "text" in intent else 4
        if method == "fullmatch":
            weight += 13 if "invalid" in intent else 7
        if method in {"split", "rsplit"}:
            parent = unit.parents.get(plan.anchor)
            if isinstance(parent, ast.Call) and not parent.args:
                weight -= 12
            if isinstance(parent, ast.Call) and len(parent.args) == 2:
                weight += 6
                if _is_remainder(unit, parent):
                    weight += 6
    if rule == "builtin":
        if code in {"all", "any"}:
            weight += 12 if new in intent else 4
        if code == "int" and "round" not in intent:
            weight -= 6
    if rule == "boolean" and {"any", "all"} & intent:
        weight += 4
    if rule == "tie-order":
        weight += 6
    return weight


def _is_remainder(unit: Unit, call: ast.Call) -> bool:
    """A field split from a previous remainder can itself contain the separator."""
    if not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name):
        return False
    for node in ast.walk(unit.tree):
        if (
            not isinstance(node, ast.Assign)
            or len(node.targets) != 1
            or not isinstance(node.targets[0], ast.Tuple)
            or node.lineno >= call.lineno
            or not isinstance(node.value, ast.Call)
        ):
            continue
        fields, first = node.targets[0].elts, node.value
        if (
            fields
            and isinstance(fields[-1], ast.Name)
            and fields[-1].id == call.func.value.id
            and isinstance(first.func, ast.Attribute)
            and first.func.attr == "split"
            and first.args
            and ast.unparse(first.args[0]) == ast.unparse(call.args[0])
        ):
            return True
    return False


def _rank(
    unit: Unit,
    rank: int,
    plan: Plan,
    prompt: set[str],
    summary: set[str],
    intent: set[str],
    frames: set[str],
    previous: tuple[Observation, ...],
) -> Ranked | None:
    if any(c.node in unit.annotations for c in plan.changes):
        return None
    snippet = unit.snippet
    line = unit.line(plan.anchor)
    weight = _weight(unit, plan, intent) - rank * 2
    # A precise production frame and measured coverage are independent observations.
    if f"{snippet.path}:{line}" in frames:
        weight += 11
    parent = unit.parents.get(plan.anchor)
    expression = (
        parent if isinstance(parent, ast.Call) and parent.func is plan.anchor else plan.anchor
    )
    terms = words(ast.unparse(expression))
    weight += min(5, 2 * len(terms & prompt))
    # The leading symptom usually describes the broken path. Later clauses
    # often specify behavior to preserve. Use this only as a tie-breaker.
    weight += min(4, 2 * len(terms & summary))
    counts = unit.hits.get(line, (0, 0))
    if snippet.failed_count:
        if counts[0]:
            weight += round(13 * ochiai(*counts, snippet.failed_count))
        elif counts[1]:
            weight -= 22
        elif not any(f for f, _ in unit.hits.values()):
            weight -= 15
        else:
            weight -= 4
    for attempt in previous:
        if attempt.target == snippet.key and attempt.rule == plan.rule and attempt.regressed:
            weight -= 3
    if weight < 3:
        return None
    return Ranked(weight, unit, plan, counts)


def candidates(
    ctx: Context, issue: str, evidence: str, previous: tuple[Observation, ...] = ()
) -> list[Ranked]:
    units = []
    for rank, snippet in enumerate(ctx.snippets):
        try:
            units.append((rank, Unit(snippet)))
        except (SyntaxError, ValueError, RecursionError):
            continue
    parameters = signatures([unit.tree for _, unit in units])
    intent, prompt, frames = concepts(issue), words(issue), set(evidence.split())
    summary = words(re.split(r"[.!?。！？](?:\s|$)", issue, maxsplit=1)[0])
    ranked = []
    for rank, unit in units:
        try:
            for plan in islice(_plans(unit, intent, parameters, issue), 256):
                result = _rank(unit, rank, plan, prompt, summary, intent, frames, previous)
                if result:
                    ranked.append(result)
        except (RecursionError, ValueError):
            continue
    return sorted(ranked, key=lambda candidate: -candidate.score)


def _render(files: dict[str, str], candidate: Ranked) -> str:
    path = candidate.unit.snippet.path
    before = files[path]
    try:
        after = rewrite(before, candidate.unit, candidate.plan)
        if not after or after == before:
            return ""
        # Static validity is part of generating a proposal. No code executes here.
        compile(after, path, "exec", dont_inherit=True)
        return make_diff(path, before, after)
    except (ValueError, RecursionError, SyntaxError, OverflowError):
        return ""


def _combine(first: Ranked, next_plan: Ranked) -> Ranked | None:
    if first.unit is not next_plan.unit:
        return None
    combined = Plan(
        "combine-progress",
        "上轮减少了原始失败且没有回归，在同一片段上合并另一处修改。",
        next_plan.score,
        (*first.plan.changes, *next_plan.plan.changes),
    )
    return Ranked(next_plan.score + 4, first.unit, combined, first.counts)


def propose(
    files: dict[str, str],
    ctx: Context,
    issue: str,
    evidence: str,
    tried: Collection[str],
    history: tuple[Observation, ...],
) -> Proposal | None:
    ranked = candidates(ctx, issue, evidence, history)
    # Only combine disjoint anchors if a previously *counted* attempt improved
    # the baseline without losing any green tests. The combined plan costs a turn.
    helpful = {a.diff for a in history if a.improved}
    available = []
    seen = set(tried)
    partial = None
    for item in ranked[:64]:
        diff = _render(files, item)
        if diff in helpful:
            partial = item
        if not diff or diff in seen:
            continue
        seen.add(diff)
        available.append((item, diff))
        if len(available) == 4 and (partial or not helpful):
            break
    if not available:
        return None
    if partial:
        for item, _ in available[:4]:
            pair = _combine(partial, item)
            if pair and (diff := _render(files, pair)) and diff not in seen:
                available.append((pair, diff))
                break
        available.sort(key=lambda p: -p[0].score)
    winner, diff = available[0]
    return Proposal(
        diff,
        winner.plan.rule,
        winner.target,
        winner.plan.reason,
        tuple(item.describe() for item, _ in available[:3]),
    )
