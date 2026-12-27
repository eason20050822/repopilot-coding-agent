"""Apply bounded, exact-context unified diffs to an exclusive sandbox snapshot.

Line numbers are hints. No guessed replacements, renames, file creation, test
edits or shell commands. Each replace is atomic; multi-file failures trigger a
compensating rollback. This is not a crash-safe filesystem transaction.
"""

from __future__ import annotations

import codecs
import difflib
import os
import re
import stat
import tempfile
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from threading import RLock

from .collection import test_file_patterns

_MAX_SOURCE = 1 << 20
_MAX_PATCH = 256 << 10
_MAX_FILES, _MAX_HUNKS = 16, 128
_NO_EOL = "\\ No newline at end of file"
_DEVICE = re.compile(r"^(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[1-9¹²³]) *(?:\.|$)", re.I)
_HEADER = re.compile(r"@@ -(\d{1,8})(?:,(\d{1,8}))? \+(\d{1,8})(?:,(\d{1,8}))? @@(?: .*)?")
_LOCK = RLock()


class PatchError(ValueError):
    """A malformed, unsafe, stale or ambiguous patch."""


def _check_path(name: str) -> None:
    parts = name.split("/")
    if any(
        not part
        or part.startswith(".")
        or part.endswith((" ", "."))
        or _DEVICE.match(part)
        or re.search(r'[\\:*?"<>|\x00-\x1f]', part)
        for part in parts
    ):
        raise PatchError(f"Unsafe relative path: {name!r}")
    lower = name.casefold().split("/")
    filename = lower[-1]
    if (
        not name.endswith(".py")
        or any(p in {"test", "tests", "venv", "__pycache__", "site-packages"} for p in lower)
        or filename
        in {"conftest.py", "test.py", "tests.py", "sitecustomize.py", "usercustomize.py"}
        or filename.startswith("test_")
        or filename.endswith(("_test.py", "_tests.py"))
    ):
        raise PatchError(f"Only Python source outside tests is editable: {name}")


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _target(root: Path, name: str) -> Path:
    _check_path(name)
    if _is_link(root.lstat()) or root.resolve(strict=True) != root:
        raise PatchError("Workspace changed or is a link")
    path = root
    for part in name.split("/"):
        path /= part
        info = path.lstat()
        if _is_link(info):
            raise PatchError(f"Link or reparse point: {name}")
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > _MAX_SOURCE:
        raise PatchError(f"Expected an unlinked, regular source file up to 1 MiB: {name}")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root) or resolved != path:
        raise PatchError(f"Target escapes the workspace or uses an alias: {name}")
    return path


def _lines(text: str) -> list[str]:
    """Split only on LF, preserving the final line and any existing CRLF."""
    *body, last = text.split("\n")
    return [s + "\n" for s in body] + ([last] if last else [])


def make_diff(path: str, before: str, after: str) -> str:
    """Produce a reviewable text diff, including GNU missing-newline markers."""
    _check_path(path)
    if max(len(before), len(after)) > _MAX_SOURCE or "\0" in before + after:
        raise PatchError("Source too large or binary")
    lines = difflib.unified_diff(
        _lines(before.removeprefix("\ufeff").replace("\r\n", "\n")),
        _lines(after.removeprefix("\ufeff").replace("\r\n", "\n")),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
    )
    return "".join(_terminated(line) for line in lines)


def _terminated(line: str) -> str:
    return line if line.endswith("\n") else f"{line}\n{_NO_EOL}\n"


@dataclass(frozen=True)
class _Hunk:
    start: int
    body: list[tuple[str, str]]


def _hunk(lines: list[str], pos: int, delta: int) -> tuple[_Hunk, int, int]:
    match = _HEADER.fullmatch(lines[pos])
    if not match:
        raise PatchError("Malformed hunk header")
    start, old, new_start, new = (int(n if n is not None else 1) for n in match.groups())
    if not old or not start:
        raise PatchError("An exact source anchor is required")
    if start + delta != new_start + (new == 0):
        raise PatchError("Inconsistent hunk coordinates")
    pos += 1
    body: list[tuple[str, str]] = []
    removed = added = 0
    while removed < old or added < new:
        if pos >= len(lines) or not lines[pos] or lines[pos][0] not in " +-":
            raise PatchError("Truncated hunk")
        op, text = lines[pos][0], lines[pos][1:]
        pos += 1
        if pos < len(lines) and lines[pos] == _NO_EOL:
            pos += 1
        else:
            text += "\n"
        body.append((op, text))
        removed += op != "+"
        added += op != "-"
    if removed != old or added != new or all(op == " " for op, _ in body):
        raise PatchError("Invalid hunk sizes or empty change")
    return _Hunk(start, body), pos, delta + new - old


def _parse(diff: str) -> dict[str, list[_Hunk]]:
    if not diff or len(diff.encode("utf-8")) > _MAX_PATCH or "\0" in diff:
        raise PatchError("Patch is empty, binary or exceeds 256 KiB")
    diff = diff.replace("\r\n", "\n")
    if "\r" in diff:
        raise PatchError("Bare CR in patch")
    lines = diff.removesuffix("\n").split("\n")
    files: dict[str, list[_Hunk]] = {}
    pos = 0
    while pos < len(lines):
        git = None
        if lines[pos].startswith("diff --git "):
            git = lines[pos]
            pos += 1
            if pos < len(lines) and re.fullmatch(
                r"index [0-9a-f]+\.\.[0-9a-f]+(?: 100(?:644|755))?", lines[pos]
            ):
                pos += 1
        if pos + 1 >= len(lines) or not (
            lines[pos].startswith("--- ") and lines[pos + 1].startswith("+++ ")
        ):
            raise PatchError("Expected --- and +++ headers")
        old, new = (s[4:].split("\t", 1)[0] for s in lines[pos : pos + 2])
        if git and git != f"diff --git {old} {new}":
            raise PatchError("Inconsistent git header")
        if old.startswith("a/") and new.startswith("b/"):
            old, new = old[2:], new[2:]
        _check_path(old)
        if old != new or old.casefold() in {p.casefold() for p in files}:
            raise PatchError("Renamed or duplicate target")
        if len(files) == _MAX_FILES:
            raise PatchError("Too many files")
        pos += 2
        hunks = files[old] = []
        delta = 0
        while pos < len(lines) and lines[pos].startswith("@@"):
            if len(hunks) == _MAX_HUNKS:
                raise PatchError("Too many hunks")
            hunk, pos, delta = _hunk(lines, pos, delta)
            hunks.append(hunk)
        if not hunks:
            raise PatchError("Patch has no hunks")
    return files


@dataclass(frozen=True)
class _Window:
    """Zero-based, half-open ranges with three extra context lines on either side."""

    old_start: int
    old_end: int
    new_start: int
    new_end: int

    def relocate(self, header: str) -> str:
        """Translate difflib's two window-relative line numbers to file coordinates."""

        def shift(match: re.Match[str]) -> str:
            sign, number = match.groups()
            offset = self.old_start if sign == "-" else self.new_start
            return f"{sign}{int(number) + offset}"

        return re.sub(r"([-+])(\d+)", shift, header)


def _rewrite(path: str, data: bytes, hunks: list[_Hunk]) -> _Edit:
    source = data.decode("utf-8-sig")
    normalized = source.replace("\r\n", "\n")
    if "\0" in source or "\r" in normalized:
        raise PatchError("Unsupported binary or bare CR source")
    original = _lines(source)
    # The sentinels make a last line without a newline an exact anchor, too.
    haystack = "\n" + normalized + "\0"
    eol = "\r\n" if "\r\n" in source else "\n"
    result: list[str] = []
    windows: list[_Window] = []
    cursor = last_start = 0
    unchanged = False
    for hunk in hunks:
        anchor = "\n" + "".join(text for op, text in hunk.body if op != "+")
        if not anchor.endswith("\n"):
            anchor += "\0"
        offset = haystack.find(anchor)
        if offset < 0:
            raise PatchError(f"Source context mismatch near line {hunk.start}")
        if haystack.find(anchor, offset + 1) >= 0:
            raise PatchError(f"Ambiguous context near line {hunk.start}")
        index = haystack.count("\n", 0, offset)
        if index < cursor or hunk.start <= last_start:
            raise PatchError("Overlapping or out-of-order hunks")
        unchanged |= any(s.strip() for s in original[cursor:index])
        result.extend(original[cursor:index])
        cursor, last_start = index, hunk.start
        old_start, new_start = max(0, index - 3), max(0, len(result) - 3)
        for op, text in hunk.body:
            if op == "+":
                result.append(text.replace("\n", eol))
            else:
                if cursor >= len(original) or original[cursor].replace("\r\n", "\n") != text:
                    raise PatchError("Invalid source line ending in hunk")
                if op == " ":
                    result.append(original[cursor])
                    unchanged |= bool(original[cursor].strip())
                cursor += 1
        if windows and windows[-1].old_end >= old_start:
            previous = windows.pop()
            old_start, new_start = previous.old_start, previous.new_start
        windows.append(_Window(old_start, cursor + 3, new_start, len(result) + 3))
    if not unchanged and not any(s.strip() for s in original[cursor:]):
        raise PatchError("Whole-file replacement is forbidden")
    result.extend(original[cursor:])
    if any(not s.endswith("\n") for s in result[:-1]):
        raise PatchError("Misplaced final-newline marker")
    output = "".join(result).encode("utf-8")
    if data.startswith(codecs.BOM_UTF8):
        output = codecs.BOM_UTF8 + output
    if len(output) > _MAX_SOURCE or output == data:
        raise PatchError("Patched file is too large or unchanged")
    return _Edit(path, data, output, tuple(windows))


@dataclass(frozen=True)
class _Edit:
    path: str
    before: bytes
    after: bytes
    windows: tuple[_Window, ...] = ()

    def reverse(self) -> _Edit:
        return _Edit(self.path, self.after, self.before)

    def git_diff(self) -> str:
        # Diff only verified regions. On long repeated files a whole-file
        # SequenceMatcher can turn a one-line edit into thousands of deletions.
        old = _lines(self.before.decode("utf-8"))
        new = _lines(self.after.decode("utf-8"))
        body = [f"--- a/{self.path}\n+++ b/{self.path}\n"]
        for window in self.windows:
            lines = difflib.unified_diff(
                old[window.old_start : window.old_end], new[window.new_start : window.new_end]
            )
            for line in islice(lines, 2, None):  # one file header across all windows
                body.append(window.relocate(line) if line.startswith("@@") else _terminated(line))
        return "".join(body)


def _check_snapshot(root: Path, edit: _Edit) -> Path:
    target = _target(root, edit.path)
    if target.read_bytes() != edit.before:
        raise PatchError(f"File changed since review: {edit.path}")
    return target


def _write(root: Path, edit: _Edit) -> None:
    target = _check_snapshot(root, edit)
    temp = tempfile.NamedTemporaryFile(dir=target.parent, prefix=".rp-", delete=False)
    try:
        with temp:
            temp.write(edit.after)
            temp.flush()
            os.fsync(temp.fileno())
        os.chmod(temp.name, stat.S_IMODE(target.stat().st_mode))
        os.replace(temp.name, target)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def _commit(root: Path, edits: tuple[_Edit, ...]) -> None:
    done: list[_Edit] = []
    try:
        for edit in edits:
            _check_snapshot(root, edit)
        for edit in edits:
            _write(root, edit)
            done.append(edit)
    except (OSError, PatchError) as exc:
        failed = []
        for edit in reversed(done):
            try:
                _write(root, edit.reverse())
            except (OSError, PatchError):
                failed.append(edit.path)
        if failed:
            raise PatchError(f"Rollback incomplete, discard sandbox: {failed}") from exc
        if isinstance(exc, PatchError):
            raise
        raise PatchError("Could not commit patch to sandbox") from exc


@dataclass
class Receipt:
    """In-memory undo log. Refuses to destroy changes made after this patch."""

    _root: Path
    _edits: tuple[_Edit, ...] = field(repr=False)
    _undone: bool = False

    @property
    def paths(self) -> list[str]:
        return [edit.path for edit in self._edits]

    def git_diff(self) -> str:
        """Render the applied changes against the exact original worktree bytes.

        Recompute hunk offsets after relocation. Unlike the normalized proposal,
        Git's context must include any UTF-8 BOM, CRLF and missing final newline.
        Write the result as UTF-8 with newline translation disabled.
        """
        return "".join(edit.git_diff() for edit in self._edits)

    def rollback(self) -> None:
        with _LOCK:
            if not self._undone:
                _commit(self._root, tuple(e.reverse() for e in reversed(self._edits)))
                self._undone = True


def apply_diff(root: Path, diff: str) -> Receipt:
    """Preflight every hunk before modifying any file inside the workspace."""
    with _LOCK:
        try:
            root = Path(root)
            if _is_link(root.lstat()):
                raise PatchError("Workspace must not be a link")
            root = root.resolve(strict=True)
            edits = []
            try:
                patterns = test_file_patterns(root)
            except ValueError as exc:
                raise PatchError(str(exc)) from exc
            for path, hunks in _parse(diff).items():
                if any(Path(path).match(pattern) for pattern in patterns):
                    raise PatchError(f"Project test files are read-only: {path}")
                before = _target(root, path).read_bytes()
                edits.append(_rewrite(path, before, hunks))
            receipt = Receipt(root, tuple(edits))
            _commit(root, receipt._edits)
            return receipt
        except (OSError, UnicodeError, RuntimeError) as exc:
            raise PatchError("Expected existing UTF-8 files under a valid workspace") from exc
