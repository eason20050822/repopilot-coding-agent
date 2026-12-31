"""Deterministic projections. The actual Qwen tokenizer admits the longest usable projection."""

from __future__ import annotations

from collections.abc import Callable

from .trace import short

LIMIT = 250
# arguments, local changes, preview width, path length
LEVELS = ((5, 3, 52, 16), (4, 2, 36, 12), (3, 2, 25, 9), (2, 1, 18, 6), (1, 1, 10, 3), (1, 0, 6, 0))


def _pairs(data, count, width):
    return ", ".join(f"{short(k, 16)}={short(v, width)}" for k, v in list(data.items())[:count])


def _value(call):
    if call["yields"]:
        return "yields " + ", ".join(call["yields"])
    if call["exit"] == "return":
        return str(call["return"])
    return call["exit"]


def _sample(call, limit, before, focus):
    args, changes, width, steps = limit
    ordered = sorted(
        call["args"].items(), key=lambda kv: (kv[0] not in focus, kv[0] in {"self", "cls"})
    )
    state = {k: v for k, v in call["args"].items()}
    for index, delta in call["changes"]:
        if before is not None and index >= before:
            break
        state.update(delta)
    if before is None:
        state.update(call["locals"])
    new = {k: v for k, v in state.items() if call["args"].get(k) != v}
    values = _pairs(dict(ordered), args, width)
    if changes and new:
        values += " | " + _pairs(new, changes, width)
    if steps:
        route = call["path"][:steps]
        values += " @" + ",".join(map(str, route))
        if len(call["path"]) > steps or call["truncated"] or call["exit"] == "incomplete":
            values += "…"
    return values + " -> " + short(_value(call), width)


def render(focus: dict, level: int) -> str:
    if level == len(LEVELS):
        return "Trace preview unavailable within budget. Preserve all passing checks."
    spec = LEVELS[level]
    if focus["status"] in {"drift", "unobserved"}:
        return "No reliable trace for a failing call. Preserve all passing checks."
    name = focus["function"]["qualname"]
    failure, controls = focus["failure"], focus["controls"]
    pair = controls[0]["delta"] if controls else {}
    line = pair.get("first_divergence_line")
    before = pair.get("common_steps") if line else None
    different = set(pair.get("variables", {}))
    info = [f"Observed {short(name, 42)} (@source lines)."]
    info.append("FAIL test: " + _sample(failure, spec, before, different))
    if not controls:
        info.append("No passing test observed in this function. Preserve all passing checks.")
    else:
        for i, control in enumerate(controls[: 2 if level < 3 else 1], 1):
            delta = control["delta"]
            steps = delta["common_steps"] if delta["first_divergence_line"] else None
            info.append(f"PASS {i}: " + _sample(control, spec, steps, different))
        if line:
            tag = (focus["sites"].get(str(line)) or [str(line)])[0]
            info.append(
                f"First split {short(tag, 36)}: FAIL to {pair['fail_next']}, PASS 1 to {pair['pass_next']}."
            )
        elif pair["status"] == "same_path":
            info.append("Same path for FAIL and PASS 1. Check values.")
        else:
            info.append("No definite split in the common prefix.")
        info.append("Preserve PASS behavior and outputs. No example-specific fixes.")
    return "\n".join(info)


def build(focus: dict, tokenize: Callable[[str], list[int]] | None = None) -> dict:
    """A byte bound is the standalone fallback. The experiment passes llama.cpp /tokenize."""
    measure = tokenize or (lambda s: list(s.encode()))
    sizes = []
    for n in range(len(LEVELS) + 1):
        card = render(focus, n)
        ids = measure(card)
        if not ids or not all(type(t) is int and 0 <= t < 1_000_000 for t in ids):
            raise ValueError("Tokenizer returned invalid token ids")
        sizes.append(len(ids))
        if sizes[-1] <= LIMIT:
            return {
                "text": card,
                "ids": ids,
                "sizes": sizes,
                "level": n,
                "measure": "llama.cpp" if tokenize else "bytes",
            }
    raise ValueError("Unable to respect the card budget")


def verify(focus: dict, card: dict) -> None:
    n, ids, sizes = card["level"], card["ids"], card["sizes"]
    if (
        type(n) is not int
        or not 0 <= n <= len(LEVELS)
        or card["measure"] != "llama.cpp"
        or card["text"] != render(focus, n)
        or len(sizes) != n + 1
        or any(type(x) is not int or x <= LIMIT for x in sizes[:-1])
        or sizes[-1] != len(ids)
        or not 1 <= len(ids) <= LIMIT
        or any(type(t) is not int or not 0 <= t < 1_000_000 for t in ids)
    ):
        raise ValueError("Inconsistent trace card or token count")
