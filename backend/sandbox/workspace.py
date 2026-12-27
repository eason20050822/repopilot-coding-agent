"""A bounded source snapshot. Never follow links, or patch the source tree."""

from __future__ import annotations

import math
import os
import re
import stat
import tempfile
from collections.abc import Callable
from pathlib import Path

from .runner import TestResult, run_in_copy

_SKIP = {
    ".git",
    ".svn",
    ".hg",
    ".venv",
    ".tox",
    ".nox",
    "venv",
    ".local",
    ".ssh",
    ".aws",
    ".azure",
    ".kube",
    ".gnupg",
    ".cache",
    ".hypothesis",
    ".mypy_cache",
    ".pytest_cache",
    ".pytest-scratch",
    ".ruff_cache",
    "__pycache__",
    "__pypackages__",
    "node_modules",
    "dist",
    "build",
    ".idea",
    ".vscode",
    ".env",
    ".envrc",
    ".netrc",
    ".pypirc",
    ".npmrc",
    ".yarnrc",
    ".yarnrc.yml",
    ".git-credentials",
    "id_rsa",
    "id_ed25519",
}
_VENV = re.compile(r"^(?:\.venv|venv(?:[._-]|\d))")
_SKIP_SUFFIXES = (".pyc", ".pyo", ".env", ".pem", ".key", ".pfx", ".p12", ".jks")
_DEVICE = re.compile(r"^(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[1-9¹²³]) *(?:\.|$)", re.I)
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class SandboxError(ValueError):
    """A source, path, or command rejected by the sandbox policy."""


def _check_part(name: str) -> None:
    if not name or name.endswith((" ", ".")) or _INVALID.search(name) or _DEVICE.match(name):
        raise SandboxError(f"Unsafe path component: {name!r}")


def _check_kind(path: Path, info: os.stat_result) -> None:
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    if stat.S_ISLNK(info.st_mode) or reparse:
        raise SandboxError(f"Link or reparse point blocked: {path.name}")
    if stat.S_ISREG(info.st_mode) and info.st_nlink > 1:
        raise SandboxError(f"Hard link blocked: {path.name}")
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
        raise SandboxError(f"Special file blocked: {path.name}")


def resolve_path(root: Path, relative: str) -> Path:
    """Validate each existing component and permit a missing target for new patches."""
    if not isinstance(relative, str) or not relative:
        raise SandboxError("A non-empty relative path is required")
    _check_kind(root, root.lstat())
    root = root.resolve(strict=True)
    path = root
    for name in relative.replace("\\", "/").split("/"):
        _check_part(name)
        path = path / name
        try:
            _check_kind(path, path.lstat())
        except FileNotFoundError:
            pass
    if not path.resolve().is_relative_to(root):
        raise SandboxError("Path escapes the workspace")
    return path


def _snapshot(source: Path, destination: Path, max_files: int, max_bytes: int) -> None:
    if destination.is_relative_to(source):
        raise SandboxError("The input repository must not contain the temporary directory")
    remaining = max_bytes
    pending = [(source, destination, 0)]
    while pending:
        directory, target, depth = pending.pop()
        if depth > 64:
            raise SandboxError("Repository is too deeply nested")
        target.mkdir()
        with os.scandir(directory) as entries:
            for entry in entries:
                lower = entry.name.lower()
                if (
                    lower in _SKIP
                    or (_VENV.match(lower) and entry.is_dir(follow_symlinks=False))
                    or lower.startswith((".env.", ".env-", ".env_"))
                    or lower.endswith(_SKIP_SUFFIXES)
                ):
                    continue
                _check_part(entry.name)
                max_files -= 1
                if max_files < 0:
                    raise SandboxError("Repository entry limit exceeded")
                src, dst = Path(entry.path), target / entry.name
                # Windows DirEntry.stat() may report st_nlink=0 even for hard
                # links. Query the path itself without following reparse points.
                info = src.lstat()
                _check_kind(src, info)
                if stat.S_ISDIR(info.st_mode):
                    pending.append((src, dst, depth + 1))
                    continue
                if info.st_size > remaining:
                    raise SandboxError("Repository byte limit exceeded")
                # Copy bytes rather than permissions or links. Check again while
                # reading, since a file can grow between stat() and open().
                with src.open("rb") as original, dst.open("xb") as copy:
                    while block := original.read(128 * 1024):
                        remaining -= len(block)
                        if remaining < 0:
                            raise SandboxError("Repository byte limit exceeded")
                        copy.write(block)


class Workspace:
    """A patchable copy, with another disposable snapshot per pytest invocation.

    This protects against accidental changes, not hostile code. Only select
    trusted repositories. For arbitrary submissions use a separate, locked-down
    VM or container without access to the host filesystem or network.
    """

    def __init__(
        self,
        source: Path,
        *,
        max_files: int = 5000,
        max_bytes: int = 64 * 1024 * 1024,
    ):
        self.source = Path(source)
        self.max_files = max_files
        self.max_bytes = max_bytes
        self._temp: tempfile.TemporaryDirectory | None = None
        self.root: Path

    def __enter__(self) -> Workspace:
        if self._temp is not None:
            raise SandboxError("Workspace is already open")
        if not self.source.is_dir():
            raise SandboxError("Expected a repository directory")
        _check_kind(self.source, self.source.lstat())
        self._temp = tempfile.TemporaryDirectory(prefix="repopilot-")
        try:
            self.root = Path(self._temp.name).resolve() / "repo"
            _snapshot(self.source.resolve(), self.root, self.max_files, self.max_bytes)
        except BaseException:
            self.close()
            raise
        return self

    def close(self) -> None:
        if self._temp is not None:
            self._temp.cleanup()
            self._temp = None

    def __exit__(self, *_: object) -> None:
        self.close()

    def _ensure_open(self) -> None:
        if self._temp is None:
            raise SandboxError("Use 'with Workspace(source) as ws' first")

    def resolve(self, relative: str) -> Path:
        self._ensure_open()
        return resolve_path(self.root, relative)

    def run(
        self,
        command: list[str],
        timeout: float = 15,
        on_line: Callable[[str], None] | None = None,
    ) -> TestResult:
        if command != ["pytest"]:
            raise SandboxError("Command blocked. Only ['pytest'] is allowed")
        return self.run_pytest(timeout, on_line)

    def run_pytest(
        self,
        timeout: float = 15,
        on_line: Callable[[str], None] | None = None,
        *,
        trace_files: tuple[str, ...] = (),
    ) -> TestResult:
        self._ensure_open()
        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (float, int))
            or not math.isfinite(timeout)
            or not 0 < timeout <= 300
        ):
            raise SandboxError("Timeout must be in (0, 300] seconds")
        with Workspace(
            self.root, max_files=self.max_files, max_bytes=self.max_bytes
        ) as verification:
            return run_in_copy(verification.root, timeout, on_line, trace_files=trace_files)
