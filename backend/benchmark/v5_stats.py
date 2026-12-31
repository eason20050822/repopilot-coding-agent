"""Paired inference. A project (or sensitivity cluster) is indivisible across attempts."""

from __future__ import annotations

import math
from collections import Counter
from functools import lru_cache
from random import Random
from typing import NamedTuple

SEED = 20261231
DRAWS = 50_000


class Pair(NamedTuple):
    left: int
    left_n: int
    right: int
    right_n: int


def _validate(rows: tuple[Pair, ...]) -> None:
    if not rows or any(
        not all(type(x) is int for x in r)
        or not (0 <= r.left <= r.left_n and 0 <= r.right <= r.right_n)
        for r in rows
    ):
        raise ValueError("Invalid paired counts")


def pool(rows) -> Pair:
    return Pair(*(sum(col) for col in zip(*rows, strict=True)))


def _estimate(counts: Pair) -> float | None:
    a, n, b, m = counts
    return (b * n - a * m) / (n * m) if n and m else None


def exchange(rows: tuple[Pair, ...]) -> dict:
    """Exact two-sided cluster label swaps, preserving unequal numbers of compiled edits.

    DP counts assignments by their left-hand sums. The pooled right-hand totals
    are determined by the left. Use integer comparisons for all ties.
    """
    _validate(rows)
    a, n, b, m = pool(rows)
    observed, denominator = abs(b * n - a * m), n * m
    states = Counter({(0, 0): 1})
    for row in rows:
        after = Counter()
        for (hits, count), multiplicity in states.items():
            after[hits + row.left, count + row.left_n] += multiplicity
            after[hits + row.right, count + row.right_n] += multiplicity
        states = after
    valid = extreme = 0
    for (hits, count), weight in states.items():
        rest = n + m - count
        if not rest or not count:
            continue
        delta = abs((a + b - hits) * count - hits * rest)
        valid += weight
        if denominator and delta * denominator >= observed * count * rest:
            extreme += weight
    return {
        "p": extreme / valid if denominator and valid else None,
        "tail": extreme,
        "assignments": valid,
        "undefined": 2 ** len(rows) - valid,
    }


def _percentile(values: list[float], numerator: int) -> float:
    i, remainder = divmod((len(values) - 1) * numerator, 40)
    return values[i] + (values[i + 1] - values[i]) * (remainder / 40) if remainder else values[i]


@lru_cache(maxsize=128)
def bootstrap(rows: tuple[Pair, ...], draws: int = DRAWS) -> dict:
    """Resample intact pairs. Quantiles are empirical, with linear interpolation."""
    _validate(rows)
    if type(draws) is not int or draws < 1:
        raise ValueError("Invalid number of bootstrap draws")
    rng = Random(SEED)
    n = len(rows)
    values = []
    for _ in range(draws):
        a = b = denominator_a = denominator_b = 0
        for _ in range(n):
            x, nx, y, ny = rows[rng.randrange(n)]
            a += x
            denominator_a += nx
            b += y
            denominator_b += ny
        if denominator_a and denominator_b:
            values.append((b * denominator_a - a * denominator_b) / (denominator_a * denominator_b))
    values.sort()
    return {
        "ci": [_percentile(values, 1), _percentile(values, 39)] if values else None,
        "draws": draws,
        "seed": SEED,
        "undefined": draws - len(values),
    }


def rate(rows: tuple[Pair, ...], *, draws: int = DRAWS) -> dict:
    _validate(rows)
    counts = pool(rows)
    return {
        "pairs": len(rows),
        "totals": list(counts),
        "difference": _estimate(counts),
        "permutation": exchange(rows),
        "bootstrap": dict(bootstrap(rows, draws)),
    }


def _lower(x: int, n: int) -> float:
    """One tail of a 97.5% Clopper-Pearson interval, by binomial tail inversion."""
    if x == 0:
        return 0.0
    lo, hi = 0.0, 1.0
    for _ in range(64):
        p = (lo + hi) / 2
        tail = math.fsum(math.comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(x, n + 1))
        if tail > 0.0125:
            hi = p
        else:
            lo = p
    return lo


def binary(rows: tuple[Pair, ...]) -> dict:
    """Exact McNemar test. Conservative 95% CI for the paired risk difference."""
    _validate(rows)
    if any(r.left_n != 1 or r.right_n != 1 for r in rows):
        raise ValueError("A binary endpoint must have one measurement per arm per subject")
    gains = sum(r.right > r.left for r in rows)
    losses = sum(r.left > r.right for r in rows)
    d, n = gains + losses, len(rows)
    tail = sum(math.comb(d, k) for k in range(min(gains, losses) + 1))
    # Union bound for the two marginal disagreement probabilities. Includes d=0.
    low = _lower(gains, n) - (1 - _lower(n - losses, n))
    high = (1 - _lower(n - gains, n)) - _lower(losses, n)
    return {
        "pairs": n,
        "totals": list(pool(rows)),
        "right_only": gains,
        "left_only": losses,
        "difference": (gains - losses) / n,
        "p": min(1.0, 2 * tail / 2**d),
        "ci": [low, high],
    }


def holm(*pvalues: float | None) -> list[float | None]:
    """A missing endpoint cannot confer a multiplicity discount."""
    if any(p is not None and not 0 <= p <= 1 for p in pvalues):
        raise ValueError("Invalid probability")
    answers = [None] * len(pvalues)
    floor = 0.0
    numeric = sorted((p, i) for i, p in enumerate(pvalues) if p is not None)
    for j, (p, i) in enumerate(numeric):
        floor = max(floor, min(1.0, (len(pvalues) - j) * p))
        answers[i] = floor
    return answers


def compare(left: dict, right: dict, families: dict | None = None, *, draws: int = DRAWS) -> dict:
    """Inputs contain only project-level outcomes and counts from full-suite evidence."""
    if not left or set(left) != set(right):
        raise ValueError("Missing or unpaired project")
    keys = sorted(left)
    counts = {
        k: Pair(left[k]["losses"], left[k]["compiled"], right[k]["losses"], right[k]["compiled"])
        for k in keys
    }

    def endpoint(label):
        return tuple(
            Pair(int(bool(left[k][label])), 1, int(bool(right[k][label])), 1) for k in keys
        )

    solved = endpoint("passed")
    regression = rate(tuple(counts.values()), draws=draws)
    repair = binary(solved)
    p_fix, p_loss = holm(repair["p"], regression["permutation"]["p"])
    result = {
        "repair": {**repair, "holm": p_fix},
        "regression": {**regression, "holm": p_loss},
        "accepted": binary(endpoint("accepted")),
        "any_loss": binary(endpoint("losses")),
    }
    if families is not None:
        members = list(families.values())
        if any(not group for group in members) or sorted(k for g in members for k in g) != keys:
            raise ValueError("Families must partition the original pairs")
        by_key = dict(zip(keys, solved, strict=True))
        result["families"] = {
            label: rate(tuple(pool(table[k] for k in family) for family in members), draws=draws)
            for label, table in [("regression", counts), ("repair", by_key)]
        }
    return result
