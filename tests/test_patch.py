"""Git-style text patching, path confinement, and transactional undo."""

from __future__ import annotations

import codecs
import os
import stat
from pathlib import Path

import pytest

from backend.sandbox.patch import PatchError, apply_diff, make_diff

OLD = "def price(amount):\n    return amount - 1\n"
NEW = OLD.replace("- 1", "+ 1")
DIFF = make_diff("cart.py", OLD, NEW)


def put(root: Path, path: str = "cart.py", text: str = OLD) -> Path:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode())
    return target


@pytest.mark.parametrize("before_final", [True, False])
@pytest.mark.parametrize("after_final", [True, False])
@pytest.mark.parametrize("eol", ["\r\n", "\n"])
@pytest.mark.parametrize("bom", [b"", codecs.BOM_UTF8])
def test_roundtrip_bytes_and_idempotent_rollback(tmp_path, eol, before_final, after_final, bom):
    old = OLD.rstrip("\n") + "\n" * before_final
    new = NEW.rstrip("\n") + "\n" * after_final
    target = tmp_path / "cart.py"
    original = bom + old.replace("\n", eol).encode()
    target.write_bytes(original)
    # Editors commonly read CRLF as LF, while the diff travels over CRLF.
    patch = make_diff("cart.py", old, new).replace("\n", "\r\n")
    receipt = apply_diff(tmp_path, patch)
    assert receipt.paths == ["cart.py"]
    assert target.read_bytes() == bom + new.replace("\n", eol).encode()
    receipt.rollback()
    receipt.rollback()
    assert target.read_bytes() == original


def test_relocates_exact_stale_line_numbers_in_two_hunks(tmp_path):
    source = "".join(f"x{i} = {i}\n" for i in range(22))
    edit = source.replace("x1 = 1\n", "").replace("x20 = 20", "z = 22\ny = 10")
    patch = make_diff("src/大 纲.py", source, edit)
    assert patch.count("@@ -") == 2
    prefix = "# inserted since indexing\n"
    target = put(tmp_path, "src/大 纲.py", prefix + source)
    undo = apply_diff(tmp_path, patch)
    assert target.read_bytes().decode() == prefix + edit
    undo.rollback()
    assert target.read_bytes().decode() == prefix + source


@pytest.mark.parametrize(
    ("source", "change"),
    [
        ("X\nY\nZ\n", "Y\nZ\n"),
        ("X\nY\nZ\n", "X\nY\n"),
        ("X\nY\nZ\n", "W\nX\nY\nZ\n"),
        ("X\nY\nZ", "X\nY\nZ\nW\n"),
        ("X\nY\nZ\n", "X\nY\nZ\nW"),
    ],
)
def test_insertion_deletion_and_eof(tmp_path, source, change):
    target = put(tmp_path, text=source)
    apply_diff(tmp_path, make_diff("cart.py", source, change))
    assert target.read_bytes().decode() == change


def test_accept_git_preamble_and_function_name_and_preserve_mode(tmp_path):
    target = put(tmp_path)
    target.chmod(0o755)
    mode = stat.S_IMODE(target.stat().st_mode)
    patch = "diff --git a/cart.py b/cart.py\nindex 2acff..012fe 100755\n"
    patch += DIFF.replace("@@\n", "@@ def price(amount):\n")
    apply_diff(tmp_path, patch.rstrip("\n"))
    assert target.read_text() == NEW
    assert stat.S_IMODE(target.stat().st_mode) == mode


def test_accept_plain_headers_and_timestamps(tmp_path):
    target = put(tmp_path)
    patch = DIFF.replace("a/cart.py", "cart.py\t2024").replace("b/cart.py", "cart.py\t2025")
    apply_diff(tmp_path, patch)
    assert target.read_text() == NEW


@pytest.mark.parametrize(
    "name",
    [
        "../cart.py",
        "src/../cart.py",
        "/cart.py",
        r"..\cart.py",
        "C:/cart.py",
        r"\\server\cart.py",
        "cart.py:alt.py",
        "CON.py",
        "NUL.py",
        "prn.py",
        "src//cart.py",
        ".git/hooks/post.py",
        "src/./cart.py",
        "src./cart.py",
        "src /cart.py",
        "TESTS/cart.py",
        "tests/support.py",
        "test/thing.py",
        "test_cart.py",
        "src/cart_test.py",
        "src/CONftest.py",
        "pytest.ini",
        "setup.cfg",
        "notes.txt",
        "sitecustomize.py",
        ".venv/lib/cart.py",
    ],
)
def test_reject_paths_in_generated_and_submitted_diff(tmp_path, name):
    with pytest.raises(PatchError):
        make_diff(name, OLD, NEW)
    with pytest.raises(PatchError):
        apply_diff(tmp_path, DIFF.replace("cart.py", name))


@pytest.mark.parametrize(
    "patch",
    [
        "",
        DIFF + DIFF,
        DIFF + "extra\n",
        "prose before\n" + DIFF,
        "diff --git a/foo.py b/foo.py\n" + DIFF,
        DIFF.replace("b/cart.py", "b/foo.py"),
        DIFF.replace("-1,2", "-1,3"),
        DIFF.replace("+1,2", "+2,2"),
        DIFF.replace("+1,2", "+1,1"),
        DIFF.replace("def price", "def other"),
        DIFF.replace("return", "\0return"),
        DIFF.replace("+ 1", "- 1"),
        "--- a/cart.py\n+++ b/cart.py\n@@ -0,0 +1 @@\n+injected\n",
        "--- a/cart.py\n+++ b/cart.py\n@@ -1 +1 @@\n def price(amount):\n",
        "--- a/cart.py\n+++ b/cart.py\n@@ -1 +1 @@\n-def price(amount):\n",
        "--- a/cart.py\n+++ b/cart.py\n@@ -1 +1 @@\n-def price(amount):\n+stub\n"
        "\\ No newline at end of file\n",
        "--- a/cart.py\n+++ b/cart.py\n@@ -1 +1 @@\n-def price(amount):\n+stub\n"
        "@@ -1 +1 @@\n-def price(amount):\n+stub2\n",
        "x" * (256 * 1024 + 1),
    ],
    ids=lambda p: repr(p[:28]),
)
def test_reject_malformed_or_unsafe_edits(tmp_path, patch):
    target = put(tmp_path)
    with pytest.raises(PatchError):
        apply_diff(tmp_path, patch)
    assert target.read_text() == OLD


def test_whole_file_replacement_rejected_even_with_blank_context(tmp_path):
    target = put(tmp_path, text=OLD + "\n")
    with pytest.raises(PatchError, match="Whole-file"):
        apply_diff(tmp_path, make_diff("cart.py", OLD + "\n", "answer = 3\n\n"))
    assert target.read_text() == OLD + "\n"


def test_even_at_exact_line_number_duplicate_context_is_ambiguous(tmp_path):
    target = put(tmp_path, text=OLD * 2)
    with pytest.raises(PatchError, match="Ambiguous"):
        apply_diff(tmp_path, DIFF)
    assert target.read_text() == OLD * 2


def test_multifile_preflight_never_applies_partial_changes(tmp_path):
    first = put(tmp_path)
    second = put(tmp_path, "calc.py", "x = 2")
    with pytest.raises(PatchError, match="context mismatch"):
        apply_diff(tmp_path, DIFF + make_diff("calc.py", OLD, NEW))
    assert first.read_text() == OLD
    assert second.read_text() == "x = 2"


def test_multifile_failed_replace_restores_previous_files(tmp_path, monkeypatch):
    first = put(tmp_path)
    second = put(tmp_path, "calc.py")
    replace = os.replace

    def fail_second(src, dst):
        if dst == second:
            raise OSError("simulated disk error")
        replace(src, dst)

    monkeypatch.setattr(os, "replace", fail_second)
    with pytest.raises(PatchError, match="commit"):
        apply_diff(tmp_path, DIFF + make_diff("calc.py", OLD, NEW))
    assert first.read_text() == second.read_text() == OLD
    assert not list(tmp_path.glob(".rp-*"))


def test_multifile_undo_does_not_destroy_edits(tmp_path):
    first = put(tmp_path)
    second = put(tmp_path, "calc.py")
    receipt = apply_diff(tmp_path, DIFF + make_diff("calc.py", OLD, NEW))
    assert receipt.paths == ["cart.py", "calc.py"]
    first.write_bytes(b"user change\n")
    with pytest.raises(PatchError, match="changed"):
        receipt.rollback()
    assert first.read_text() == "user change\n"
    assert second.read_text() == NEW
    first.write_bytes(NEW.encode())
    receipt.rollback()
    assert first.read_text() == second.read_text() == OLD


def test_no_follow_hardlinks(tmp_path):
    outside = put(tmp_path, "other.py")
    (tmp_path / "cart.py").hardlink_to(outside)
    with pytest.raises(PatchError):
        apply_diff(tmp_path, DIFF)
    assert outside.read_text() == OLD


def test_no_follow_symlinks(tmp_path):
    outside = put(tmp_path / "outside")
    root = tmp_path / "workspace"
    root.mkdir()
    if os.name == "nt":
        # Windows ordinary accounts can create directory junctions without
        # developer mode. They are reparse points, not POSIX symlinks.
        import _winapi

        _winapi.CreateJunction(str(outside.parent), str(root / "src"))
    else:
        (root / "src").symlink_to(outside.parent, target_is_directory=True)
    with pytest.raises(PatchError):
        apply_diff(root, make_diff("src/cart.py", OLD, NEW))
    with pytest.raises(PatchError):
        apply_diff(root / "src", DIFF)
    assert outside.read_text() == OLD
