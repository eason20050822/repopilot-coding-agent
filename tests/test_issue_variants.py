"""Check every published prompt, paired run and aggregate. CI also reruns the experiment."""

import json
from pathlib import Path

import pytest

from backend.benchmark.catalog import catalog
from backend.benchmark.issue_variants import tickets
from backend.benchmark.metrics import aggregate
from backend.benchmark.run_swe_eval import fingerprint
from backend.graph.types import Report

ROOT = Path(__file__).resolve().parents[1] / "backend" / "benchmark"


def test_only_entry_prefix_changes_inside_each_pair():
    prompts = tickets()
    assert len(prompts) == 40
    for case, (original, _) in catalog().items():
        pair = prompts[case]
        prefix, body = pair["named"].split("。", 1)
        entry = prefix.removeprefix("相关入口 ")
        assert entry and entry in original.issue
        assert entry not in pair["plain"] and body == pair["plain"]
        assert any("\u4e00" <= char <= "\u9fff" for char in body)
    assert "iter_readings" in prompts["027"]["named"]
    assert "KeywordWatch" in prompts["036"]["named"]


@pytest.mark.parametrize("base", [ROOT, ROOT / "references" / "3.14"], ids=["3.11", "3.14"])
def test_prompt_archive_is_complete_and_paired(base):
    main = json.loads((base / "results.json").read_bytes())
    record = json.loads((base / "issue_variants.json").read_bytes())["experiment"]
    assert record["source_sha256"] == main["source_sha256"] == fingerprint()
    assert record["prompts"] == tickets()
    arms = record["arms"]
    assert arms.keys() == {"v1/plain", "v1/named", "v2/plain", "v2/named"}
    solved = {}
    for key, arm in arms.items():
        version = key.split("/")[0]
        reports = []
        solved[key] = set()
        assert arm["runs"].keys() == record["prompts"].keys()
        for case, row in arm["runs"].items():
            ref = main["versions"][version]["runs"][case]["RepoPilot-Full"]
            assert row["baseline_passed"] == ref["baseline_passed"]
            assert row["baseline_failed"] == ref["baseline_failed"]
            assert row["status"] in {"passed", "failed"}
            report = Report(
                **row,
                version=version,
                strategy="RepoPilot-Full",
                engine="local",
                runner="langgraph",
                summary="",
                duration_ms=0,
            )
            assert 0 <= len(report.attempts) <= 3
            assert any(a.passed for a in report.attempts) == (report.status == "passed")
            if report.status == "passed":
                solved[key].add(case)
            reports.append(report)
        assert aggregate(reports) == arm["metrics"]
    # These are the directions of the four changes discussed in the report.
    assert solved["v2/named"] - solved["v2/plain"] == {"007", "009"}
    assert solved["v2/plain"] - solved["v2/named"] == {"003", "011"}
    assert len(solved["v2/plain"]) == 22
