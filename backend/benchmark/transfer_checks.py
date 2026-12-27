"""Independent, post-hoc tests for public winners. Never imported by a repair run.

Each function below is copied to a temporary tests/ directory after inference.
The isolated suite supplies the implementation under test as the single argument.
"""

import ast
from itertools import combinations, combinations_with_replacement, permutations, product


def check_bucketsort(fn):
    for size in range(6):
        for values in product(range(3), repeat=size):
            for bound in (3, 6):
                assert fn(list(values), bound) == sorted(values)


def check_find_first_in_sorted(fn):
    for size in range(6):
        for items in combinations_with_replacement(range(-1, 3), size):
            for value in range(-2, 4):
                expected = items.index(value) if value in items else -1
                assert fn(list(items), value) == expected


def check_flatten(fn):
    for value in (None, 0, "", (3, 9), False, {"value": 2}):
        for depth in range(7):
            nested = value
            for _ in range(depth):
                nested = [[], nested, []]
            result = fn([[value], nested, [[], [value]]])
            assert iter(result) is result
            assert list(result) == [value] * 3


def check_kheapsort(fn):
    for size in range(6):
        for items in permutations(range(size)):
            displacement = max((abs(i - x) for i, x in enumerate(items)), default=0)
            for k in range(displacement, size + 1):
                assert list(fn(list(items), k)) == sorted(items)


def check_knapsack(fn):
    for opts in ([], [(2, 3), (2, 5), (1, 4)], [(4, 9), (3, 3), (1, 1), (1, 7)], [(1, 3)] * 4):
        for capacity in range(9):
            values = [
                sum(v for _, v in chosen)
                for count in range(len(opts) + 1)
                for chosen in combinations(opts, count)
                if sum(w for w, _ in chosen) <= capacity
            ]
            assert fn(capacity, opts[:]) == max(values)


def check_kth(fn):
    for size in range(1, 6):
        for values in product((-2, 0, 4), repeat=size):
            for k, expected in enumerate(sorted(values)):
                assert fn(list(values), k) == expected


def check_lcs_length(fn):
    strings = ["".join(chars) for n in range(5) for chars in product(("A", "中"), repeat=n)]
    for a, b in product(strings, repeat=2):
        lengths = [j - i for i in range(len(a) + 1) for j in range(i, len(a) + 1) if a[i:j] in b]
        assert fn(a, b) == max(lengths)


def check_next_palindrome(fn):
    numbers = [str(i) for i in range(10_002) if str(i) == str(i)[::-1]]
    for before, after in zip(numbers[:-1], numbers[1:], strict=True):
        assert fn(list(map(int, before))) == list(map(int, after))


def check_next_permutation(fn):
    for size in range(2, 7):
        ordered = list(permutations(range(size)))
        for items, following in zip(ordered[:-1], ordered[1:], strict=True):
            assert fn(list(items)) == list(following)


def check_quicksort(fn):
    for size in range(7):
        for items in product((-1, 0, 3), repeat=size):
            assert fn(list(items)) == sorted(items)


def check_shunting_yard(fn):
    signs = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/"}
    for ops in product("+-*/", repeat=3):
        tokens = [11, ops[0], 7, ops[1], 4, ops[2], 3]
        tree = ast.parse(" ".join(map(str, tokens)), mode="eval")

        def postfix(node):
            if isinstance(node, ast.Constant):
                return [node.value]
            return [*postfix(node.left), *postfix(node.right), signs[type(node.op)]]

        assert fn(tokens[:]) == postfix(tree.body)


def check_wrap(fn):
    for text in ("hi", "three words here", "two  spaces", "abcdef", " a", "x y "):
        for columns in range(1, len(text) + 2):
            lines = fn(text, columns)
            assert "".join(lines) == text
            assert all(len(line) <= columns for line in lines)
            if columns >= len(text):
                assert lines == [text]
