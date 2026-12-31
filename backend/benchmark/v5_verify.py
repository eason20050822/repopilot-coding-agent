"""Offline evidence audit. This module never runs a generated edit or invokes a model."""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import datetime

from backend.harness_v4.edits import sha
from backend.harness_v4.execution import valid_base, verdict
from backend.harness_v4.protocol import ROUNDS
from backend.harness_v5 import card, delta, ranking, sandbox, trace
from backend.harness_v5.edits import outputs_for
from backend.harness_v5.symbols import Symbols

from . import v4_lock, v4_verify, v5_lock
from .freeze import SEAL
from .v4_harness import VERSIONS, read
from .v5_design import ARMS, base_view, convert, key, outcomes, prompts, slots
from .v5_study import _digest, require_complete


def _time(value: str) -> datetime:
    t = datetime.fromisoformat(value)
    if t.tzinfo is None:
        raise ValueError("Timestamp has no zone")
    return t


def _suite(test):
    groups = [test[k] for k in ("passed", "failed", "skipped")]
    nodes = [k for g in groups for k in g]
    if (
        len(set(nodes)) != len(nodes)
        or any(sorted(g) != g for g in groups)
        or test["timed_out"] != (test["returncode"] == 124)
        or type(test["duration_ms"]) is not int
        or test["duration_ms"] < 0
    ):
        raise ValueError("Invalid pytest receipt")


def _trace(row: dict, historical: dict):
    observation = row["observation"]
    base, instrumented = row["baseline"], observation["suite"]
    _suite(base)
    _suite(instrumented)
    valid_base(base)
    if (
        row["prepared_sha256"] != _digest(row)
        or not sandbox.same_cases(base, historical["baseline"])
        or any(row[k] != historical[k] for k in ("files", "issue"))
    ):
        raise ValueError("Changed baseline or context")
    records = observation["records"]
    if (
        observation["budget"] != trace.MAX_EVENTS
        or observation["valid"]
        != (
            sandbox.same_cases(base, instrumented)
            and set(base["passed"] + base["failed"]) <= records.keys()
        )
        or (not observation["valid"] and records)
    ):
        raise ValueError("Invalid, leaked, or excessive observation")
    functions = Symbols(row["files"]).functions
    for name, record in records.items():
        if (
            name not in base["passed"] + base["failed"] + base["skipped"]
            or not 0 <= record["events"] <= observation["budget"]
            or (record["limited"] and record["events"] != observation["budget"])
            or not record["functions"].keys() <= functions.keys()
            or sum(len(f["calls"]) for f in record["functions"].values()) > trace.MAX_CALLS
        ):
            raise ValueError("Unexpected trace subject, budget or production scope")
        for symbol, stats in record["functions"].items():
            fn = functions[symbol]
            lines = set(stats["lines"])
            if not lines <= set(range(fn["first"], fn["end"] + 1)) or len(stats["calls"]) > min(
                trace.MAX_PER_SYMBOL, stats["count"]
            ):
                raise ValueError("Unexpected call or line")
            for call in stats["calls"]:
                if (
                    len(call["path"]) > trace.MAX_PATH
                    or not set(call["path"]) <= lines
                    or len(call["changes"]) > trace.MAX_CHANGES
                    or len(call["args"]) > trace.MAX_NAMES
                    or len(call["locals"]) > trace.MAX_NAMES
                    or any(not 0 <= i < len(call["path"]) for i, _ in call["changes"])
                    or len(call["yields"]) > 4
                    or call["exit"] not in ("suspended", "raised", "incomplete", "return")
                ):
                    raise ValueError("Invalid call summary")
    focus = delta.select(row["files"], base, observation)
    if row["focus"] != focus:
        raise ValueError("Trace Delta selection or invariant changed")
    card.verify(focus, row["card"])


def _proposal(files: dict, arm: str, turn: dict, exact: bool):
    p = turn["proposal"]
    digest = p["sha256"]
    if (
        bool(p["reason"]) == bool(digest)
        or bool(p["diff"]) != bool(digest)
        or (digest and digest != sha(p["diff"]))
        or turn["review"] not in (("approved", "denied") if digest else ("blocked",))
    ):
        raise ValueError("Invalid review or diff digest")
    # CPython's unparse, symtable and syntax errors depend on the minor version.
    # Always check anchors and identity. Re-run the compiler on its recorded minor.
    if exact:
        rebuilt = convert(arm, turn["reply"], files)
        if p["reason"] == rebuilt["reason"] == "syntax":
            rebuilt["detail"] = p["detail"]
        if rebuilt != p:
            raise ValueError("Reply does not reproduce recorded preflight")
    if arm != "v4" and digest:
        outputs_for(files, p["diff"])
        symbols = Symbols(files)
        for edit in p["edits"]:
            symbols.resolve({k: v for k, v in edit.items() if k not in ("op", "pieces")})
        cost = sum(c["nodes"] for e in p["edits"] for c in e["pieces"])
        if not 1 <= len(p["edits"]) <= 2 or p["cost"] != cost or cost < 1:
            raise ValueError("Incorrect micro-edit cost")


def _turn(row: dict, arm: str, i: int, seen: set, exact: bool):
    turns = row["arms"][arm]["turns"]
    turn = turns[i]
    previous = turns[:i]
    raw = {k: v for k, v in turn.items() if k != "turn_sha256"}
    if sha(json.dumps(raw, sort_keys=True)) != turn["turn_sha256"]:
        raise ValueError("Online receipt hash mismatch")
    v4_verify._check_receipt(turn, seen)
    if turn["reservation"]["request_sha256"] != sha(json.dumps(turn["request"], sort_keys=True)):
        raise ValueError("Unmatched request charge")
    _proposal(row["files"], arm, turn, exact)
    digest = turn["proposal"]["sha256"]
    duplicate = bool(digest) and any(t["proposal"]["sha256"] == digest for t in previous)
    if (
        duplicate != turn["duplicate"]
        or (turn["applied"] and turn["review"] != "approved")
        or (turn["compiled"] and (not turn["applied"] or turn["error"]))
        or (not turn["compiled"] and not (turn["error"] or turn["proposal"]["reason"]))
        or turn["rolled_back"] != (turn["applied"] and (arm != "v4" or not turn["passed"]))
    ):
        raise ValueError("Inconsistent review, compilation, duplicate or rollback")
    test = turn["test"]
    expected = {"fixed": [], "regressions": [], "passed": False}
    if test is not None:
        _suite(test)
        expected = verdict(row["baseline"], test)
    if any(turn[k] != v for k, v in expected.items()):
        raise ValueError("Incorrect online verdict")
    if arm == "v4":
        if turn["compiled"] != (test is not None) or "probe" in turn:
            raise ValueError("V4 must run a full suite without screening")
        return
    probe = turn["probe"]
    if turn["compiled"] != (probe is not None):
        raise ValueError("Missing or extraneous subset")
    if probe is not None:
        _suite(probe["test"])
        plan = ranking.schedule(
            row["baseline"], delta.coverage(row["observation"]), turn["proposal"]
        )
        if probe != sandbox.assess(plan, probe["test"], probe):
            raise ValueError("Incorrect probe plan, evidence or result")
    before = {**turn, "test": None, "fixed": [], "regressions": [], "passed": False}
    why = ranking.decision([*previous, before])
    if (
        why != turn["decision"]
        or (why == "full") != (test is not None)
        or ranking.rank([*previous, turn]) != turn["board"]
    ):
        raise ValueError("Incorrect rank or full-suite selection")


def _schedule(group: str, cohort: dict) -> list[tuple[datetime, datetime]]:
    sessions, rows = cohort["sessions"], cohort["runs"]
    records = defaultdict(list)
    intervals = []
    for session in sessions.values():
        a, b, c, d = [_time(session[k]) for k in ("acquired", "ready", "stopped", "released")]
        if (
            not a <= b <= c <= d
            or session["poll_seconds"] != 15
            or session["polls"] < 0
            or session["wait_ms"] < 0
        ):
            raise ValueError("Invalid GPU session")
        intervals.append((a, d))
    for wave in range(1, ROUNDS + 1):
        queue = [
            (n, a) for n, a in slots(group, rows, wave) if len(rows[n]["arms"][a]["turns"]) >= wave
        ]
        past = {
            n: {**r, "arms": {a: {"turns": v["turns"][: wave - 1]} for a, v in r["arms"].items()}}
            for n, r in rows.items()
        }
        requests = prompts(past, queue)
        previous = None
        for name, arm in queue:
            slot = key(name, arm)
            history = rows[name]["arms"][arm]["turns"]
            t = history[wave - 1]
            charged = t["reservation"]
            owner = charged["session"]
            session = sessions[owner]
            started = _time(t["started_at"])
            after = rows[name]["prepared_at"] if wave == 1 else history[wave - 2]["finished_at"]
            if (
                t["request"] != requests[slot]
                or not _time(after)
                <= _time(session["ready"])
                <= _time(charged["at"])
                <= started
                <= _time(session["stopped"])
                <= _time(t["finished_at"])
                or (previous and previous > started)
            ):
                raise ValueError("Prompt, sequence, lease or start time mismatch")
            previous = started
            records[owner].append(slot)
    if dict(records) != {s: session["slots"] for s, session in sessions.items()}:
        raise ValueError("Unmatched lease or slot")
    return intervals


def _timelines(cohorts: dict, published: str):
    end = _time(published)
    online, shadows, extra = [], [], []
    for cohort in cohorts.values():
        for row in cohort["runs"].values():
            for v in row["arms"].values():
                online.extend(_time(t["finished_at"]) for t in v["turns"])
                for r in v["shadow"]:
                    if r is not None:
                        _suite(r["test"])
                        shadows.append((_time(r["started_at"]), _time(r["finished_at"])))
                if v["extra"] is not None:
                    extra.append((_time(v["accept_started_at"]), _time(v["accept_finished_at"])))
    close = max(online)
    if close > end or any(not close <= a <= b <= end for a, b in shadows):
        raise ValueError("Shadow measurements must come after every online verdict")
    close = max([close, *(b for _, b in shadows)])
    if any(not close <= a <= b <= end for a, b in extra):
        raise ValueError("Acceptance must be strictly post-inference and post-shadow")


def audit(study: dict) -> dict:
    """Reconstruct all prompts, trace cards, ranks and primary observations."""
    ident = study["identity"]
    rev = ident.get("protocol_commit", "")
    if not re.fullmatch(r"[0-9a-f]{40}", rev) or ident != {
        **v5_lock.identity(),
        "protocol_commit": rev,
    }:
        raise ValueError("Incorrect pre-registration")
    historical = read(v4_lock.OUTPUT)
    if study["quixbugs_license"] != historical["quixbugs_license"]:
        raise ValueError("QuixBugs license must accompany the data")
    cohorts = study["cohorts"]
    require_complete(cohorts, shadow=True)
    sealed = read(SEAL)["baseline"]
    seen, spans, results = set(), [], {}
    for group, cohort in cohorts.items():
        rows = cohort["runs"]
        control = historical["cohorts"][group]
        if list(rows) != list(control["runs"]) or cohort["python"] != control["python"]:
            raise ValueError("Mismatched subject population, order or interpreter")
        exact = sys.version_info[:2] == VERSIONS[group]
        results[group] = {a: {} for a in ARMS[group]}
        for name, row in rows.items():
            _trace(row, control["runs"][name])
            for arm in ARMS[group]:
                variant = row["arms"][arm]
                for i in range(len(variant["turns"])):
                    _turn(row, arm, i, seen, exact)
                view = {**base_view(row, arm), "extra": variant["extra"]}
                accepted = v4_verify._additional(group, name, view, sealed.get(name, {}))
                results[group][arm][name] = {**outcomes(row, arm), "accepted": accepted}
        spans.extend(_schedule(group, cohort))
    spans.sort()
    if any(left[1] > right[0] for left, right in zip(spans, spans[1:], strict=False)):
        raise ValueError("Overlapping GPU leases")
    _timelines(cohorts, study["published_at"])
    return results


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--check", action="store_true", required=True)
    report = audit(read(v5_lock.OUTPUT))
    for group, variants in report.items():
        mode = "exact" if sys.version_info[:2] == VERSIONS[group] else "portable"
        for arm, items in variants.items():
            print(
                group,
                mode,
                arm,
                len(items),
                "pairs",
                sum(v["passed"] for v in items.values()),
                "passed",
            )
