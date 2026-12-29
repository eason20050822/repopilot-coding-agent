"""Independent checks for the ten public programs without an older property check.

Copied into an extra test file only AFTER prediction. No solver imports this module.
"""

from itertools import combinations, permutations, product


def check_find_in_sorted(fn):
    for items in ([], [4], [-1, 2], [2, 2, 3], list(range(-4, 9, 2))):
        for value in range(-5, 10):
            index = fn(items[:], value)
            if value in items:
                assert 0 <= index < len(items) and items[index] == value
            else:
                assert index == -1


def check_is_valid_parenthesization(fn):
    for size in range(8):
        for letters in product("()", repeat=size):
            expression = residue = "".join(letters)
            while "()" in residue:
                residue = residue.replace("()", "")
            assert fn(expression) == (not residue)


def check_levenshtein(fn):
    for a, b, n in (
        ("a", "", 1),
        ("a", "a", 0),
        ("abc", "abc", 0),
        ("abc", "axc", 1),
        ("this", "his", 1),
        ("left", "lift", 1),
        ("book", "back", 2),
        ("kitten", "sitting", 3),
    ):
        assert fn(a, b) == fn(b, a) == n


def check_lis(fn):
    for n in range(1, 6):
        for permutation in permutations(range(n)):
            sizes = [
                k
                for k in range(1, n + 1)
                if any(list(t) == sorted(t) for t in combinations(permutation, k))
            ]
            assert fn(list(permutation)) == max(sizes)


def check_longest_common_subsequence(fn):
    def subsequences(text):
        return {"".join(cs) for k in range(len(text) + 1) for cs in combinations(text, k)}

    for a, b in product(["", "x", "xx", "yx", "xy", "yxy", "xyyx"], repeat=2):
        valid = subsequences(a) & subsequences(b)
        best = fn(a, b)
        assert best in valid and len(best) == max(map(len, valid))


def check_max_sublist_sum(fn):
    for n in range(6):
        for terms in product((-2, 0, 3), repeat=n):
            optimum = max(sum(terms[i:j]) for j in range(n + 1) for i in range(j + 1))
            assert fn(list(terms)) == optimum


def check_mergesort(fn):
    for n in range(6):
        for values in product((-2, 0, 3), repeat=n):
            assert fn(list(values)) == sorted(values)


def check_possible_change(fn):
    for coins in ([1], [2, 3], [1, 3, 5], [2, 5, 9]):
        for total in range(1, 13):
            counts = product(*(range(total // c + 1) for c in coins))
            ways = sum(
                sum(c * n for c, n in zip(coins, vector, strict=True)) == total for vector in counts
            )
            assert fn(coins[:], total) == ways


def check_powerset(fn):
    for n in range(6):
        items = list(range(n))
        actual = fn(items[:])
        assert len(actual) == 2**n
        assert all(len(t) == len(set(t)) for t in actual)
        expected = {frozenset(t) for k in range(n + 1) for t in combinations(items, k)}
        assert {frozenset(t) for t in actual} == expected


def check_rpn_eval(fn):
    for a, b in product((1.0, 2.0, 4.0), repeat=2):
        assert fn([a, b, "-"]) == a - b
        assert fn([a, b, "/"]) == a / b
        assert fn([a, b, "-", 3.0, "*"]) == (a - b) * 3.0
