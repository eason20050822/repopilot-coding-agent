"""Replay the export with real Git against the original, byte-for-byte worktree."""

from __future__ import annotations

import codecs
import os
import shutil
import subprocess

import pytest

from backend.sandbox.patch import apply_diff, make_diff


@pytest.fixture
def git(tmp_path):
    executable = shutil.which("git")
    if not executable:
        pytest.skip("Git is needed to check exported worktree patches")
    # Git hooks/CI can leave GIT_DIR and GIT_WORK_TREE pointing at the caller.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

    def run(*args, patch=b""):
        result = subprocess.run(
            [executable, "-c", "core.autocrlf=false", *args],
            cwd=tmp_path,
            env=env,
            input=patch,
            capture_output=True,
            timeout=10,
        )
        assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")

    run("init", "-q")
    return run


def check_export(root, git, proposal, expected):
    original = {name: (root / name).read_bytes() for name in expected}
    receipt = apply_diff(root, proposal)
    assert {name: (root / name).read_bytes() for name in expected} == expected
    exported = receipt.git_diff()
    receipt.rollback()
    assert {name: (root / name).read_bytes() for name in expected} == original
    git("apply", "--check", "-", patch=exported.encode())
    git("apply", "-", patch=exported.encode())
    assert {name: (root / name).read_bytes() for name in expected} == expected
    return exported


@pytest.mark.parametrize("bom", [b"", codecs.BOM_UTF8])
@pytest.mark.parametrize("eol", ["\n", "\r\n"])
@pytest.mark.parametrize(("old_end", "new_end"), [("", ""), ("\n", ""), ("", "\n"), ("\n", "\n")])
def test_git_applies_actual_sandbox_bytes(tmp_path, git, bom, eol, old_end, new_end):
    old = "def fits(weight, limit):\n    return weight < limit" + old_end
    new = "def fits(weight, limit):\n    return weight <= limit" + new_end
    (tmp_path / "cart.py").write_bytes(bom + old.replace("\n", eol).encode())
    proposal = make_diff("cart.py", old, new)
    expected = {"cart.py": bom + new.replace("\n", eol).encode()}
    exported = check_export(tmp_path, git, proposal, expected)
    if not bom and eol == "\n":
        assert exported == proposal
    assert exported.count("\\ No newline at end of file") == (not old_end) + (not new_end)


def test_git_export_relocates_hunks_and_preserves_mixed_endings(tmp_path, git):
    path = "src/大 纲.py"
    (tmp_path / "src").mkdir()
    body = "".join(f"x{i} = {i}\n" for i in range(30))
    new = body.replace("x1 = 1\n", "").replace("x20 = 20", "z = 22\ny = 10")
    prefix = "# inserted after indexing\n" * 5
    (tmp_path / path).write_bytes((prefix + body.replace("\n", "\r\n")).encode())
    (tmp_path / "price.py").write_bytes(codecs.BOM_UTF8 + b"a = 1\nb = 2")
    proposal = make_diff(path, body, new) + make_diff("price.py", "a = 1\nb = 2", "a = 0\nb = 2")
    expected = {
        path: (prefix + new.replace("\n", "\r\n")).encode(),
        "price.py": codecs.BOM_UTF8 + b"a = 0\nb = 2",
    }
    exported = check_export(tmp_path, git, proposal, expected)
    assert "@@ -1,5 +1,4 @@" in proposal
    assert "@@ -4,7 +4,6 @@" in exported
    assert exported.count("@@ -") == 3


def test_git_adds_context_to_unanchored_middle_replacement(tmp_path, git):
    source = b"x = 1\ny = 2\nz = 3\n"
    (tmp_path / "options.py").write_bytes(source)
    proposal = "--- a/options.py\n+++ b/options.py\n@@ -2 +2 @@\n-y = 2\n+y = 7\n"
    exported = check_export(tmp_path, git, proposal, {"options.py": source.replace(b"2", b"7")})
    assert " x = 1\n" in exported and " z = 3\n" in exported


def test_git_export_keeps_large_repeated_regions_out_of_small_patch(tmp_path, git):
    repeated = b"pad = 0\n" * 30000
    data = b"first = 1\n" + repeated + b"middle = 2\n" + repeated + b"last = 3\n"
    (tmp_path / "table.py").write_bytes(data)
    proposal = (
        "--- a/table.py\n+++ b/table.py\n"
        "@@ -2 +2,2 @@\n-first = 1\n+first = 100\n+extra = 1\n"
        "@@ -7 +8 @@\n-middle = 2\n+middle = 200\n"
        "@@ -25 +26 @@\n-last = 3\n+last = 300\n"
    )
    expected = (
        b"first = 100\nextra = 1\n" + repeated + b"middle = 200\n" + repeated + b"last = 300\n"
    )
    exported = check_export(tmp_path, git, proposal, {"table.py": expected})
    assert len(exported) < 500
    assert "@@ -29999,7 +30000,7 @@" in exported
    assert exported.count("@@ -") == 3


def test_git_combines_overlapping_context_windows(tmp_path, git):
    (tmp_path / "task.py").write_bytes(b"a = 1\nb = 2\nc = 3\nd = 4\ne = 5\n")
    proposal = "--- a/task.py\n+++ b/task.py\n@@ -1 +0,0 @@\n-a = 1\n@@ -4 +3 @@\n-d = 4\n+d = 7\n"
    exported = check_export(tmp_path, git, proposal, {"task.py": b"b = 2\nc = 3\nd = 7\ne = 5\n"})
    assert exported.count("@@ -") == 1
