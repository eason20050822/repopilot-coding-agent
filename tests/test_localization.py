"""Reference labels are checked against the original AST and archived LOCALIZE events."""

from __future__ import annotations

import ast
import json

import pytest

from backend.benchmark.catalog import lookup
from backend.benchmark.localization import annotations, from_replays, table
from backend.benchmark.run_swe_eval import save
from backend.config import PROJECT

PUBLIC = PROJECT / "frontend/public/data"
MAIN = PROJECT / "backend/benchmark"


def test_labels_name_real_python_functions():
    for case_id, label in annotations().items():
        _, source = lookup(case_id)
        file, name = label["target"].split(":")
        module = ast.parse((source / file).read_bytes())
        names = set()
        for node in module.body:
            if isinstance(node, (ast.AsyncFunctionDef, ast.FunctionDef)):
                names.add(node.name)
            elif isinstance(node, ast.ClassDef):
                names.update(
                    f"{node.name}.{method.name}"
                    for method in node.body
                    if isinstance(method, (ast.AsyncFunctionDef, ast.FunctionDef))
                )
        assert name in names and label["why"].strip()


def test_rankings_are_reproducible_from_all_eighty_raw_traces():
    result = json.loads((MAIN / "results.json").read_bytes())
    data = json.loads((PUBLIC / "localization.json").read_bytes())
    assert from_replays(PUBLIC, result) == data
    rows = table(result, data)
    assert "|v2|新增|15|3|12|15|8|1|" in rows
    assert "|v2|全部|40|9|35|40|33|26|" in rows
    assert "|v1|全部|40|7|37|38|24|11|" in rows
    retry = data["versions"]["v2"]["005"]
    target = data["labels"]["005"]["target"]
    assert target not in retry["rankings"][0] and target in retry["rankings"][1]
    assert not data["versions"]["v2"]["030"]["edited"]
    # Failure feedback differs across runtimes but never changes the labels.
    alternate = MAIN / "references/3.14"
    other = json.loads((alternate / "localization.json").read_bytes())
    assert data["labels"] == other["labels"]
    alternate_result = json.loads((alternate / "results.json").read_bytes())
    assert table(alternate_result, other) == rows
    data["source_sha256"] = "unrelated"
    with pytest.raises(ValueError, match="source trees"):
        table(result, data)


def test_export_single_version_does_not_mix_reference_sets(tmp_path):
    result = json.loads((MAIN / "results.json").read_bytes())
    del result["versions"]["v2"]
    traces = {
        row["id"]: {"v1": json.loads((PUBLIC / f"runs-v1/{row['id']}.json").read_bytes())["events"]}
        for row in result["cases"]
    }
    save(result, traces, tmp_path)
    generated = tmp_path / "frontend/public/data"
    locations = json.loads((generated / "localization.json").read_bytes())
    assert locations["versions"].keys() == {"v1"}
    assert locations == from_replays(generated, result)
    assert not (tmp_path / "backend/benchmark/controls.json").exists()
