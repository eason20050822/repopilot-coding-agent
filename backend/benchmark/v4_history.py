"""Reproduce the original structured adapter's failures, without changing its archive."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path

from scripts.function_adapter import convert, sources
from scripts.structured_bridge import propose, replace_body

HISTORY = Path(__file__).parent / "experiments"
ORIGINAL = {
    "loopback": "5c927363cdac1102a44a918175af08390b4c8c7b8a248456191e29e7a90dca3b",
    "structured": "305c301c64781bed9814dad794badcac5b9b6f3dcef3bdfaa820193fbb380caf",
}


def archived(mode: str) -> dict:
    content = (HISTORY / f"{mode}.json").read_bytes()
    if hashlib.sha256(content).hexdigest() != ORIGINAL[mode]:
        raise ValueError(f"Different historical inputs: {mode}")
    return json.loads(content)


def diagnose(call: dict) -> str:
    """Preserve the first exception swallowed by propose(), even within 'invalid'."""
    source = call["original"]
    raw = call["response"]
    if propose(source, raw)[1] != call["conversion"]:
        raise ValueError("Archived conversion cannot be reproduced")
    try:
        ctx = json.loads(source["messages"][1]["content"])["context"]
        reply = json.loads(raw)
        fragment = sources(ctx)[reply["slot"] - 1]
        definition = replace_body(fragment, reply["body"])
        convert(definition, ctx)
    except SyntaxError as exc:
        # CPython versions phrase the same unterminated string error differently.
        return "unclosed_string" if "string literal" in exc.msg else "syntax_other"
    except ValueError as exc:
        return {
            "Unexpected wrapper definition": "nested_definition",
            "No executable change": "unchanged_ast",
        }.get(str(exc), "invalid_other")
    return "converted"


def analyze() -> dict:
    arm = archived("structured")["arms"]["body"]
    by_id, failures, archive_labels = {}, Counter(), Counter()
    feedback = []
    unchanged_response = regressions = passed = executed = 0
    by_round = [Counter() for _ in range(3)]
    for name, row in arm["runs"].items():
        calls = row["calls"]
        answers = []
        for index, (call, attempt) in enumerate(zip(calls, row["report"]["attempts"], strict=True)):
            reason = diagnose(call)
            by_round[index][reason] += 1
            archive_labels[call["conversion"]] += 1
            if reason != "converted":
                failures[reason] += 1
            if (reason == "converted") != attempt["syntax_ok"]:
                raise ValueError("Conversion alone no longer predicts compilation")
            if index:
                message = call["original"]["messages"][1]["content"]
                feedback.append(json.loads(message)["previous_attempt"])
            executed += attempt["syntax_ok"]
            regressions += bool(attempt["regressions"])
            passed += attempt["passed"]
            answers.append(reason)
        unchanged_response += len(calls) - len({c["response"] for c in calls})
        by_id[name] = answers
    return {
        "source_sha256": ORIGINAL["structured"],
        "labels": dict(archive_labels),
        "top_three": dict(failures.most_common(3)),
        "by_round": [dict(c) for c in by_round],
        "feedback": {
            "retries": len(feedback),
            "assert_text": sum("assert " in item for item in feedback),
            "placeholder": sum("INVALID_BODY_RESPONSE" in item for item in feedback),
            "over_900_chars": sum(len(item) > 900 for item in feedback),
        },
        "compiled": executed,
        "regression_proposals": regressions,
        "solved": passed,
        "repeated_raw_answers": unchanged_response,
        "by_project": by_id,
    }


if __name__ == "__main__":
    print(json.dumps(analyze(), indent=2, ensure_ascii=False))
