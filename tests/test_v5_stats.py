"""Tiny complete enumeration is the independent oracle for the count DP."""

import itertools
from fractions import Fraction
from random import Random

import pytest

from backend.benchmark.v5_stats import Pair, binary, bootstrap, compare, exchange, holm, pool, rate


def brute(rows):
    def delta(flags):
        entries = [r[2:] + r[:2] if swap else r for r, swap in zip(rows, flags, strict=True)]
        a, n, b, m = (sum(col) for col in zip(*entries, strict=True))
        if not n or not m:
            return None
        return abs(Fraction(a, n) - Fraction(b, m))

    original = delta([False] * len(rows))
    results = [delta(flags) for flags in itertools.product([True, False], repeat=len(rows))]
    valid = [v for v in results if v is not None]
    tail = sum(v >= original for v in valid) if original is not None else 0
    return {
        "p": tail / len(valid) if original is not None else None,
        "tail": tail,
        "assignments": len(valid),
        "undefined": len(results) - len(valid),
    }


def test_exchange_exact_for_unequal_cluster_sizes_ties_and_empty_sides():
    rng = Random(2026)
    for _ in range(40):

        def arm():
            n = rng.randrange(4)
            return rng.randrange(n + 1), n

        rows = tuple(Pair(*arm(), *arm()) for _ in range(rng.randrange(1, 8)))
        assert exchange(rows) == brute(rows)
    assert exchange((Pair(1, 1, 0, 0), Pair(0, 0, 0, 1)))["undefined"] == 2


def test_all_discordant_same_direction_extreme_tail():
    units = (Pair(0, 2, 2, 2),) * 30
    assert exchange(units) == {
        "p": 2**-29,
        "tail": 2,
        "assignments": 2**30,
        "undefined": 0,
    }


def test_zero_denominator_does_not_become_zero_regression():
    result = rate((Pair(1, 2, 0, 0),) * 5, draws=101)
    assert result["difference"] is None and result["permutation"]["p"] is None
    assert result["bootstrap"]["undefined"] == 101 and result["bootstrap"]["ci"] is None
    with pytest.raises(ValueError):
        bootstrap((Pair(2, 1, 1, 1),), 1)
    with pytest.raises(ValueError):
        bootstrap((Pair(1, 1, 1, 1),), 0)


def test_percentiles_preserve_pair_and_mirror():
    counts = (Pair(1, 1, 0, 2), Pair(0, 2, 0, 3), Pair(2, 3, 1, 2))
    result = rate(counts, draws=1593)
    assert result["difference"] == pytest.approx(1 / 7 - 3 / 6)
    reverse = rate(tuple(Pair(b, m, a, n) for a, n, b, m in counts), draws=1593)
    assert result["permutation"] == reverse["permutation"]
    assert result["bootstrap"]["ci"] == pytest.approx(
        [-v for v in reversed(reverse["bootstrap"]["ci"])]
    )
    assert bootstrap((Pair(1, 3, 1, 3), Pair(2, 2, 2, 2)), 1000)["ci"] == [0, 0]


def test_binary_mcnemar_agrees_with_exchange_and_interval_not_collapsed_at_zero():
    row = (Pair(0, 1, 1, 1),) * 8 + (Pair(1, 1, 0, 1),) * 2
    assert binary(row)["p"] == 2 * (1 + 10 + 45) / 1024 == exchange(row)["p"]
    assert binary(row)["difference"] == 0.6
    no_disagreements = binary((Pair(0, 1, 0, 1),) * 30)
    upper = 1 - 0.0125 ** (1 / 30)
    assert no_disagreements["p"] == 1 and no_disagreements["ci"] == pytest.approx([-upper, upper])
    with pytest.raises(ValueError):
        binary((Pair(0, 3, 1, 2),))


def test_holm_and_family_partition():
    assert holm(0.6, 0.01, 0.02) == [0.6, 0.03, 0.04]
    assert holm(None, 0.01) == [None, 0.02]
    assert holm(0.015, 0.01) == [0.02, 0.02]
    with pytest.raises(ValueError):
        holm(1.01)
    flat = {"passed": False, "accepted": False, "compiled": 1, "losses": 1}
    good = {"passed": True, "accepted": False, "compiled": 2, "losses": 0}
    left = {"A": flat, "B": flat, "C": flat}
    right = {"A": good, "B": good, "C": good}
    groups = {"same": ["A", "B"], "other": ["C"]}
    result = compare(left, right, groups, draws=200)
    assert result["repair"]["p"] == 0.25
    assert result["regression"]["permutation"]["p"] == 0.25
    assert result["families"]["repair"]["permutation"]["p"] == 0.5
    assert result["families"]["regression"]["totals"] == [3, 3, 0, 6]
    assert result["accepted"]["p"] == 1
    assert result["any_loss"]["difference"] == -1
    with pytest.raises(ValueError):
        compare(left, right, {"same": ["A", "A", "C"]}, draws=30)
    with pytest.raises(ValueError):
        compare(left, {"A": good}, draws=30)
    assert pool((Pair(1, 2, 3, 4), Pair(2, 2, 4, 4))) == (3, 4, 7, 8)
