"""Contrast executions of the same production symbol. No test source or oracle is used."""

from __future__ import annotations

from fractions import Fraction

from .symbols import Symbols


def coverage(observation: dict) -> dict[str, dict[str, list[int]]]:
    """The probe scheduler only gets hit sets, never locals or path order."""
    if not observation["valid"]:
        return {}
    return {
        name: {key: sorted(set(row["lines"])) for key, row in rec["functions"].items()}
        for name, rec in observation["records"].items()
    }


def _score(f: int, p: int, failures: int) -> Fraction:
    return Fraction(f * f, failures * (f + p)) if f else Fraction(0)


def _common(a: list, b: list) -> int:
    for i, (x, y) in enumerate(zip(a, b, strict=False)):
        if x != y:
            return i
    return min(len(a), len(b))


def _state(call: dict, index: int) -> dict:
    result = dict(call["args"])
    for step, changes in call["changes"]:
        if step > index:
            break
        result.update(changes)
    return result


def contrast(failed: dict, passed: dict) -> dict:
    """Match by position from entry, not by set overlap or an inferred branch."""
    f, p = failed["path"], passed["path"]
    n = _common(f, p)
    fork = 0 < n < min(len(f), len(p))
    left, right = _state(failed, n - 1), _state(passed, n - 1)
    names = sorted(set(left) | set(right))
    different = {k: [left.get(k), right.get(k)] for k in names if left.get(k) != right.get(k)}
    missing = (
        failed["truncated"]
        or passed["truncated"]
        or failed["exit"] == "incomplete"
        or passed["exit"] == "incomplete"
    )
    return {
        "first_divergence_line": f[n - 1] if fork else None,
        "common_steps": n,
        "fail_next": f[n] if n < len(f) else None,
        "pass_next": p[n] if n < len(p) else None,
        "status": "fork" if fork else "partial" if missing else "same_path" if f == p else "prefix",
        "variables": different,
    }


def _samples(observation, names, symbol):
    for name in names:
        record = observation["records"][name]
        row = record["functions"].get(symbol)
        if not row:
            continue
        for i, call in enumerate(row["calls"], 1):
            if call["path"]:
                yield {
                    "test": name,
                    "call": i,
                    "invocations": row["count"],
                    "limited": record["limited"],
                    "dropped": record["dropped"],
                    **call,
                }


def _nearest(fail, pool):
    """Keep a close control, then prefer a distinct control-flow path from another test."""
    remaining = list(pool)
    chosen = []
    while remaining and len(chosen) < 2:

        def quality(x):
            same_args = sum(v == x["args"].get(k) for k, v in fail["args"].items())
            delta = contrast(fail, x)
            return (
                x["exit"] != "incomplete",
                not any(y["path"] == x["path"] for y in chosen),
                delta["status"] == "fork",
                same_args,
                delta["common_steps"],
                -x["call"],
            )

        nearest = max(remaining, key=quality)
        chosen.append({**nearest, "delta": contrast(fail, nearest)})
        remaining = [r for r in remaining if r["test"] != nearest["test"]]
    return chosen


def select(files: dict[str, str], baseline: dict, observation: dict) -> dict:
    """Prefer a real control over a high-scoring fail-only function.

    Ties use the peak per-line Ochiai score, function Ochiai score, number of
    failing tests and source order. Scores are squared for exact comparisons.
    """
    if not observation["valid"]:
        return {"status": "drift", "first_divergence_line": None}
    table = Symbols(files)
    active = {site.symbol for site in table.index.values()}
    good, bad = baseline["passed"], baseline["failed"]
    hits = coverage(observation)
    options = []
    for key, header in table.functions.items():
        if key not in active:
            continue
        negatives = list(_samples(observation, bad, key))
        if not negatives:
            continue
        positives = list(_samples(observation, good, key))
        f, p = (sum(key in hits[k] for k in group) for group in (bad, good))
        scores = {}
        for line in {i for k in bad for i in hits[k].get(key, ())}:
            nf, np = (sum(line in hits[k].get(key, ()) for k in group) for group in (bad, good))
            scores[line] = _score(nf, np, len(bad))

        def priority(sample, ratios=scores):
            return (
                max(ratios.get(n, Fraction(0)) for n in sample["path"]),
                sample["exit"] != "incomplete",
                len(set(sample["path"])),
                -sample["call"],
            )

        failure = max(negatives, key=priority)
        peak = priority(failure)[0]
        rank = bool(positives), peak, _score(f, p, len(bad)), f
        options.append((rank, key, header, failure, positives, f, p))
    if not options:
        return {"status": "unobserved", "first_divergence_line": None}
    _, key, header, failure, positives, nf, np = max(options, key=lambda r: r[0])
    matches = _nearest(failure, positives)
    line = matches[0]["delta"]["first_divergence_line"] if matches else None
    return {
        "status": "paired" if matches else "fail_only",
        "symbol": key,
        "function": header,
        "first_divergence_line": line,
        "failed_hits": nf,
        "passed_hits": np,
        "failure": failure,
        "controls": matches,
        "sites": {
            str(i): tags
            for i, tags in table.lines[header["path"]].items()
            if header["line"] <= i <= header["end"]
        },
    }
