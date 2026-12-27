"""One isolated scratch tree per local server, shared across its requests.

The transport is stateless. A revision in each result identifies the snapshot
that the caller saw. A different server gets an independent copy. Use only
with trusted clients and trusted patches: pytest runs Python, not a VM.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import ExitStack
from difflib import SequenceMatcher
from threading import Lock

from backend.benchmark.catalog import lookup
from backend.engine.context import production
from backend.indexer import RepoIndex
from backend.sandbox import Workspace
from backend.sandbox.patch import PatchError, apply_diff


class Denied(ValueError):
    """All messages here are safe for both client errors and the audit log."""


class Scratch:
    def __init__(self, case_id: str):
        self.case, self.source = lookup(case_id)
        self._stack = ExitStack()
        self._lock = Lock()
        self._closed = False
        self.revision = 0
        self._opened = False
        self.workspace: Workspace
        self.index: RepoIndex
        self.original: dict[str, str]

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._stack.close()

    def execute(self, operation: Callable, *args: object) -> dict:
        # Keep the critical section on a worker thread. Fail fast on contention
        # rather than blocking the ASGI loop or queuing many expensive test runs.
        if not self._lock.acquire(blocking=False):
            raise Denied("Workspace busy. Retry after the current call finishes.")
        try:
            if self._closed:
                raise Denied("Workspace closed.")
            if not self._opened:
                self.workspace = self._stack.enter_context(Workspace(self.source))
                self.index = RepoIndex.build(self.workspace.root)
                self.original = self.index.files.copy()
                self._opened = True
            result = operation(*args)
            return {"case_id": self.case.id, "revision": self.revision, **result}
        finally:
            self._lock.release()

    def repo_map(self, max_chars: int) -> dict:
        return {"repo_map": self.index.repo_map(max_chars), "files": list(self.index.files)}

    def inspector_arguments(self) -> dict:
        """Seed read-only requests from this scratch revision, including non-default cases."""
        candidates = self.index.candidate_files
        symbol = next(
            (
                s
                for s in self.index.symbols
                if s.path in candidates and production(s.path) and not s.name.startswith("_")
            ),
            None,
        )
        if symbol is None:
            return {}
        return {
            "read_code_slice": {
                "path": symbol.path,
                "start": symbol.start,
                "end": min(symbol.end, symbol.start + 24),
            },
            "search_symbol_refs": {"name": symbol.name},
        }

    def read(self, path: str, start: int, end: int) -> dict:
        if path not in self.index.files:
            raise Denied("Path must match an indexed, relative Python file.")
        if not start <= end < start + 200:
            raise Denied("Use an ascending range of at most 200 lines.")
        code = self.index.slice(path, start, end)
        if len(code.encode("utf-8")) > 32_768:
            raise Denied("Code slice exceeds 32 KiB. Request fewer lines.")
        return {"path": path, "start": start, "end": end, "code": code}

    def refs(self, name: str) -> dict:
        refs = self.index.refs(name)
        return {"name": name, "refs": refs[:200], "total": len(refs)}

    def check_revision(self, expected: int | None) -> None:
        if expected is not None and expected != self.revision:
            raise Denied("Stale revision. Read the workspace again before retrying.")

    def patch(self, diff: str, expected: int | None) -> dict:
        self.check_revision(expected)
        try:
            receipt = apply_diff(self.workspace.root, diff)
        except PatchError as exc:
            raise Denied(
                "Patch rejected. Check path, size, test protection and exact context."
            ) from exc
        try:
            for path in receipt.paths:
                compile(self.workspace.resolve(path).read_bytes(), path, "exec", dont_inherit=True)
            index = RepoIndex.build(self.workspace.root)
            if not set(receipt.paths) <= index.files.keys() or index.warnings:
                raise Denied("Patch broke the Python source index.")
        except Exception as exc:
            receipt.rollback()
            raise Denied("Patch failed static validation and was rolled back.") from exc
        self.index = index
        self.revision += 1
        return {"applied": True, "paths": receipt.paths}

    def tests(self, timeout: float, expected: int | None) -> dict:
        self.check_revision(expected)
        return self.workspace.run_pytest(timeout=timeout).as_dict()

    def summary(self) -> dict:
        # There is no .git in the snapshot. Compute net line counts against
        # pristine text, including when consecutive patches cancel each other.
        files = []
        for path, before in self.original.items():
            after = self.index.files[path]
            if before == after:
                continue
            changes = SequenceMatcher(
                None, before.splitlines(keepends=True), after.splitlines(keepends=True)
            )
            added = removed = 0
            for op, i, j, k, n in changes.get_opcodes():
                if op != "equal":
                    added += n - k
                    removed += j - i
            files.append({"path": path, "added": added, "removed": removed})
        return {
            "files": files,
            "added": sum(f["added"] for f in files),
            "removed": sum(f["removed"] for f in files),
        }
