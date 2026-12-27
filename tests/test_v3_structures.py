"""Structural variation, negative controls and real rollback behavior."""

import ast
import textwrap

import pytest

from backend.engine.context import Context, Slice, select_context
from backend.engine.v3.effects import inverse_methods
from backend.engine.v3.model import rewrite
from backend.engine.v3.search import candidates
from backend.indexer import RepoIndex


def options(source: str, issue: str = ""):
    text = textwrap.dedent(source).strip() + "\n"
    return candidates(Context((Slice("anonymous.py", 1, "", text),), 0), issue, "")


def transformed(source, rule, issue=""):
    choices = options(source, issue)
    plan = next((x for x in choices if x.plan.rule == rule), None)
    assert plan is not None, [x.plan.rule for x in choices]
    result = rewrite(plan.unit.source, plan.unit, plan.plan)
    assert result
    env = {}
    exec(compile(result, "demo.py", "exec", dont_inherit=True), env)
    return env


def test_codec_uses_existing_encoding_and_error_policy():
    code = """
        def receive(frames):
            for frame in frames:
                yield frame.decode("utf-16-le", errors="replace")
    """
    decode = transformed(code, "incremental-codec")["receive"]
    phrase = "π 🚆 西"
    blob = phrase.encode("utf-16-le") + b"x"
    assert "".join(decode(bytes([n]) for n in blob)) == phrase + "�"
    ambiguous = textwrap.dedent(code).replace(
        "yield frame", "print(frame.hex())\n        yield frame"
    )
    assert not any(p.plan.rule == "incremental-codec" for p in options(ambiguous))


def test_encoder_uses_a_single_byte_order_mark():
    code = """
        def output(items):
            for elem in items:
                yield elem.encode("utf-16")
    """
    stream = transformed(code, "incremental-codec")["output"]
    assert b"".join(stream(["a", "β"])) == "aβ".encode("utf-16")


def test_infer_punctuation_from_non_path_delimiters():
    code = """
        def parse(text):
            stem, sep, kind = text.partition("!")
            if stem.endswith("|"):
                raise ValueError(stem)
            return stem, sep, kind
    """
    fn = transformed(code, "scope-separator")["parse"]
    assert fn("x!r|b") == ("x!r|b", "", "")
    assert fn("x!r|b!hi!lo") == ("x!r|b", "!", "hi!lo")
    with pytest.raises(ValueError):
        fn("x!r|!z")


def test_scanner_uses_learned_pairs_dynamic_multichar_separator_and_escapes():
    code = """
        def grouped(element):
            return element.startswith("[") and element.endswith("]")
        def protected(element):
            return element.startswith("'") and element.endswith("'")
        def fields(line, divider):
            return line.split(divider)
    """
    fn = transformed(code, "protected-delimiters")["fields"]
    assert fn(r"p~~[a~~b]~~'q\'~~r'~~", "~~") == ["p", "[a~~b]", r"'q\'~~r'", ""]
    assert fn("plain", "a") == ["pl", "in"]
    with pytest.raises(ValueError):
        fn("a", "")
    assert not any(
        p.plan.rule == "protected-delimiters"
        for p in options("def split(value):\n    return value.split(';')")
    )


def test_escaping_dynamic_patterns_preserves_outer_regex():
    code = r"""
        import re as regex
        def match(entries, message):
            expr = "|".join(entries)
            return regex.findall(rf"^(?:{expr})$", message, regex.I)
    """
    fn = transformed(code, "escape-components", "literal")["match"]
    assert fn(["b*c", "d+"], "B*C") == ["B*C"]
    assert fn(["b*c", "d+"], "DD") == []
    safe = code.replace("join(entries)", "join(map(regex.escape, entries))")
    assert not any(p.plan.rule == "escape-components" for p in options(safe))


def test_signed_secondary_key_can_occupy_a_different_column():
    code = """
        def changes(pairs):
            out = []
            for start, end, amount in pairs:
                out.append((amount, True, start))
                out.append((-amount, False, end))
            return sorted(out, key=lambda v: v[2])
    """
    fn = transformed(code, "signed-ties")["changes"]
    assert [row[0] for row in fn([(2, 3, 7), (1, 2, 1)])] == [1, -1, 7, -7]
    assert not any(p.plan.rule == "signed-ties" for p in options(code.replace("-amount", "amount")))


def test_lifo_state_expansion_is_coherent_across_initialization_read_and_write():
    code = """
        def reachable(x, arcs, limit):
            stack = [(0, x)]
            seen = {x}
            expanded = []
            while stack:
                depth, state = stack.pop()
                expanded.append(state)
                if depth == limit:
                    continue
                for edge in arcs.get(state, ()):
                    if edge not in seen:
                        seen.add(edge)
                        stack.append((depth + 1, edge))
            return expanded
    """
    fn = transformed(code, "state-dimension")["reachable"]
    assert fn("p", {"p": ["q"], "q": ["p"]}, 2) == ["p", "q", "p"]
    leaked = code.replace("return expanded", "return seen")
    assert not any(p.plan.rule == "state-dimension" for p in options(leaked))
    free = code.replace("if depth == limit:", "if limit == 0:")
    assert not any(p.plan.rule == "state-dimension" for p in options(free))


def test_grouped_selection_keeps_the_external_sort_contract():
    code = """
        from collections import namedtuple
        Sample = namedtuple("Sample", "reading station")
        def minima(samples):
            result = []
            for item in sorted(samples, key=lambda s: (s.reading, s.station)):
                if result:
                    previous = result[-1]
                    if previous.station == item.station:
                        continue
                result.append(item)
            return result
    """
    env = transformed(code, "group-before-fold")
    row = env["Sample"]
    assert env["minima"]([row(3, "m"), row(2, "z"), row(4, "z")]) == [row(2, "z"), row(3, "m")]


def test_task_registry_key_must_match_the_deferred_argument():
    code = """
        import asyncio
        class Store:
            def begin(self, item, tag):
                self.jobs[tag] = asyncio.create_task(self.apply(item, tag))
            async def apply(self, payload, key):
                try:
                    self.log[key] = await payload()
                finally:
                    self.jobs.pop(key, None)
    """
    proposal = next(p for p in options(code) if p.plan.rule == "task-ownership")
    patched = rewrite(proposal.unit.source, proposal.unit, proposal.plan)
    assert patched.index("await payload()") < patched.index("current_task()")
    assert patched.count("self.jobs.get(key)") == 2
    tree = ast.parse(patched)
    assert sum(isinstance(n, ast.Await) for n in ast.walk(tree)) == 1
    assert not any(
        p.plan.rule == "task-ownership"
        for p in options(code.replace("self.jobs[tag]", "self.jobs[42]"))
    )


def test_inverse_proof_and_lifo_undo_on_one_loop(tmp_path):
    code = textwrap.dedent("""
        class Ledger:
            def plus(self, delta, ref):
                self.values[ref] += delta
            def minus(self, delta, ref):
                if delta > self.values[ref]:
                    raise ValueError()
                self.values[ref] -= delta
    """)
    assert inverse_methods(code) == {"Ledger.plus": "minus", "Ledger.minus": "plus"}
    assert not inverse_methods(code.replace("self.values[ref] +=", "self.other[ref] +="))
    assert not inverse_methods(
        code.replace("self.values[ref] +=", "print(ref); self.values[ref] +=")
    )
    source = textwrap.dedent("""
        from resource_model import Ledger
        def run(device: Ledger, operations):
            for amount, code in operations:
                device.minus(amount, code)
    """)
    (tmp_path / "resource_model.py").write_text(code)
    (tmp_path / "sample.py").write_text(source)
    index = RepoIndex.build(tmp_path, version="v3")
    ctx = select_context(index, "run", "RepoPilot-Full", "v3")
    choice = next(p for p in candidates(ctx, "atomic", "") if p.plan.rule == "compensating-batch")
    patch = rewrite(source, choice.unit, choice.plan)
    env = {}
    exec(code + patch[patch.index("def run") :], env)
    ledger = env["Ledger"]()
    ledger.values = {"odd": 7, "even": 4}
    with pytest.raises(ValueError):
        env["run"](ledger, [(1, "odd"), (3, "even"), (9, "even")])
    assert ledger.values == {"odd": 7, "even": 4}
