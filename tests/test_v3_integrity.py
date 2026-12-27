"""A frozen solver and a subsequently registered test corpus have separate identities."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.benchmark.freeze import FILES, manifest, solver_manifest, verify_solver
from backend.benchmark.generalization import SPLITS
from backend.benchmark.robustness import _restore, rename_into
from backend.config import PROJECT


def test_registered_solver_matches_every_protected_file():
    assert verify_solver() == solver_manifest()["sha256"]
    assert not any("repos/" in name or name.endswith(".json") for name in FILES)
    assert len(SPLITS["foundation"]) == 25
    assert len(SPLITS["extension"]) == 15
    assert len(SPLITS["blind"]) == 30


def test_changed_or_added_module_fails_verification(tmp_path):
    snapshot = solver_manifest()
    for name in snapshot["files"]:
        dest = tmp_path / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(
            (PROJECT / name).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        )
    lock = tmp_path / "backend/benchmark/v3_freeze.json"
    lock.write_text(json.dumps(snapshot))
    assert verify_solver(tmp_path) == snapshot["sha256"]
    (tmp_path / "backend/engine/v3/more.py").write_text("# extra\n")
    with pytest.raises(RuntimeError, match="more.py"):
        verify_solver(tmp_path)
    (tmp_path / "backend/engine/local.py").write_text("# change\n")
    with pytest.raises(RuntimeError, match="local.py"):
        verify_solver(tmp_path)


def test_manifest_distinguishes_paths_and_duplicate_files(tmp_path):
    left, right = tmp_path / "a", tmp_path / "b"
    left.write_bytes(b"same")
    right.write_bytes(b"same")
    assert manifest([left], tmp_path)["sha256"] != manifest([right], tmp_path)["sha256"]
    assert manifest([left, right], tmp_path) == manifest([right, left], tmp_path)
    with pytest.raises(ValueError):
        manifest([left, left], tmp_path)


def test_transfer_renaming_changes_only_temporary_identifiers(tmp_path: Path):
    old, new = tmp_path / "original", tmp_path / "renamed"
    old.mkdir()
    new.mkdir()
    code = 'def total(x):\n    return "total", x\n'
    (old / "ledger.py").write_text(code)
    (old / "test_flow.py").write_text(
        "from ledger import total\ndef test_late(): assert total(4)[1] == 4\n"
    )
    names = rename_into(old, new)
    assert names.keys() == {"ledger", "total", "test_late", "test_flow"}
    assert (old / "ledger.py").read_text() == code
    assert (new / (names["ledger"] + ".py")).read_text() == code.replace(
        "def total", f"def {names['total']}"
    )
    key = f"{names['test_flow']}.py::{names['test_late']}[abc]"
    assert _restore(key, {v: k for k, v in names.items()}) == "test_flow.py::test_late[abc]"
