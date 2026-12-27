"""Read-only cross-checks for the optional model and candidate studies."""

from __future__ import annotations

import json
from copy import deepcopy

import pytest

from backend.benchmark import model_report, transfer, transfer_acceptance, transfer_probes
from backend.benchmark.extra_report import (
    POOLS,
    STORE,
    candidate_group,
    read,
    validate_transfer,
)
from backend.sandbox.patch import apply_diff
from scripts import function_adapter as fn
from scripts import structured_bridge as body


def request(context: str) -> dict:
    return {
        "model": "test",
        "temperature": 0,
        "max_tokens": 2048,
        "messages": [
            {"role": "system", "content": "original"},
            {
                "role": "user",
                "content": json.dumps(
                    {"issue": "preserve order", "context": context, "previous_attempt": ""}
                ),
            },
        ],
    }


HEADER = "    @staticmethod\n    async def transform(items: tuple) -> list:\n"
BEFORE = HEADER + "        return list(reversed(items))\n"
CONTEXT = "static summary\n# example.py:3\n" + BEFORE


def test_adapters_produce_same_relocated_method_without_touching_surroundings(tmp_path):
    original = request(CONTEXT)
    saved = deepcopy(original)
    assert fn.request(original)["messages"][1] == original["messages"][1]
    schema = body.prepare(original)["response_format"]["json_schema"]["schema"]
    assert schema["properties"]["slot"]["enum"] == [1]
    assert not schema["additionalProperties"]
    diff, reason = body.propose(
        original, json.dumps({"change": "keep order", "slot": 1, "body": ["return list(items)"]})
    )
    replacement = HEADER + "        return list(items)\n"
    assert reason == "converted" and diff == fn.convert(replacement, CONTEXT)
    assert saved == original
    start = "# preserve me\nclass Example:\n"
    end = "\n    value = 42\n"
    module = tmp_path / "example.py"
    module.write_text(start + BEFORE + end, encoding="utf-8")
    apply_diff(tmp_path, diff)
    assert module.read_text(encoding="utf-8") == start + replacement + end


@pytest.mark.parametrize("slot", [True, 0, 2, -1, "1", None, [], {}])
def test_invalid_slot_is_never_interpreted_as_a_line_number(slot):
    raw = json.dumps({"change": "", "slot": slot, "body": ["return []"]})
    assert body.propose(request(CONTEXT), raw) == (body.INVALID, "invalid")


@pytest.mark.parametrize(
    "lines",
    [
        [],
        ["return 0\nvalue = 2"],
        [None],
        ["pass"] * 301,
        ["\0"],
        ["x" * 33_000],
        ["def transform():", "  pass"],
        ["return list(reversed(items))"],
        ["return +"],
    ],
)
def test_body_rejects_invalid_unchanged_and_nested_wrappers(lines):
    raw = json.dumps({"change": "validation", "slot": 1, "body": lines})
    result, reason = body.propose(request(CONTEXT), raw)
    assert result == body.INVALID and reason in ("invalid", "syntax", "unchanged")


def test_headers_evidence_and_ambiguous_targets_are_checked():
    changed = BEFORE.replace("async ", "")
    with pytest.raises(ValueError, match="signature"):
        fn.convert(changed, CONTEXT)
    duplicate = CONTEXT + "\n# other.py:19\n" + BEFORE
    with pytest.raises(ValueError, match="Ambiguous"):
        fn.convert(BEFORE, duplicate)
    extra = request(CONTEXT)
    extra["messages"][1]["content"] = json.dumps({"context": CONTEXT, "expected": "x"})
    with pytest.raises(ValueError, match="evidence"):
        body.prepare(extra)
    with pytest.raises(ValueError, match="credentials"):
        body.handler(18413, "", "token", None)
    with pytest.raises(ValueError, match="contract"):
        body.prepare({**request(CONTEXT), "temperature": 1})


@pytest.mark.parametrize("group", list(POOLS))
def test_candidate_evidence_covers_tried_and_exploratory_diffs(group):
    experiment = read(STORE / POOLS[group][1])["experiment"]
    study = read(STORE / "v3.json")
    data = candidate_group(study, group, experiment)
    rows = [r for batch in data["runs"].values() for r in batch]
    assert data["tried"] < data["total"]
    assert not any(r["extra"] and not r["extra"]["failed"] for r in rows if not r["tried"])
    batch = next(row for row in experiment["runs"].values() if row["candidates"])
    first = batch["candidates"][0]
    batch["candidates"].append(first)
    with pytest.raises(RuntimeError, match="duplicate"):
        candidate_group(study, group, experiment)
    batch["candidates"].pop()
    first["sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="identity"):
        candidate_group(study, group, experiment)


def test_counterfactual_acceptance_identity_cannot_be_substituted():
    experiment = read(STORE / POOLS["blind"][1])["experiment"]
    study = read(STORE / "v3.json")
    winner = next(
        c
        for r in experiment["runs"].values()
        for c in r["candidates"]
        if not c["tried"] and "acceptance" in c
    )
    assert winner["acceptance"]["failed_after"]
    winner["acceptance"]["extra_sha256"] = "0" * 64
    with pytest.raises(RuntimeError, match="acceptance"):
        candidate_group(study, "blind", experiment)


def test_transfer_archive_rejects_stale_and_incomplete_evidence():
    study = read(transfer.ARCHIVE)
    audit = read(transfer_acceptance.OUTPUT)
    probes = read(transfer_probes.OUTPUT)
    data = validate_transfer(study, audit, probes)
    assert sum(data["counts"].values()) == 168
    assert sum(len(r["methods"]) for r in audit["rows"]) == sum(
        len(arm["metrics"]["passed"]) for arm in study["arms"].values()
    )
    with pytest.raises(RuntimeError, match="Missing"):
        validate_transfer(study, {**audit, "rows": audit["rows"][:-1]}, probes)
    with pytest.raises(RuntimeError, match="protocol"):
        validate_transfer(study, audit, {**probes, "identity": {}})
    with pytest.raises(RuntimeError, match="loss"):
        validate_transfer(study, audit, {**probes, "loss": {}})
    probes["unguarded"][0]["patched"]["passed"].pop()
    with pytest.raises(RuntimeError, match="Guard"):
        validate_transfer(study, audit, probes)


def test_model_audit_rejects_edited_input_and_aggregate():
    archive = read(model_report.ARCHIVE)
    arm = archive["arms"]["native"]
    arm["metrics"]["proposed"] += 1
    with pytest.raises(RuntimeError, match="aggregates"):
        model_report.analyze(archive)
    arm["metrics"]["proposed"] -= 1
    call = next(iter(arm["runs"].values()))["calls"][0]
    call["input"]["temperature"] = 0.75
    with pytest.raises(RuntimeError, match="generation parameters"):
        model_report.analyze(archive)
