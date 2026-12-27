"""A read-only repository snapshot. File names provided by clients are never opened."""

from __future__ import annotations

import os
import stat
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .analysis import Edge, Module, Symbol, link
from .ranking import rank

_IGNORE = {"__pycache__", "env", "venv", "node_modules", "dist", "build", "site-packages"}
_MAX_FILE_SIZE = 1_048_576
_MAX_TOTAL_SIZE = 16 * _MAX_FILE_SIZE
_MAX_FILES = 2_000


def _linked(path: Path) -> bool:
    info = path.lstat()
    # Junctions can point outside the tree on Windows even when is_symlink() is false.
    attrs = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _sources(root: Path, warnings: list[str]) -> Iterator[tuple[str, str]]:
    total = count = 0
    for folder, dirs, files in os.walk(root, followlinks=False):
        keep = []
        for name in sorted(dirs):
            if name.startswith(".") or name.casefold() in _IGNORE:
                continue
            path = Path(folder) / name
            try:
                if not _linked(path):
                    keep.append(name)
            except OSError:
                warnings.append(f"Unreadable directory: {path.relative_to(root).as_posix()}")
        dirs[:] = keep
        for name in sorted(files):
            if name.startswith(".") or not name.endswith(".py"):
                continue
            path = Path(folder) / name
            rel = path.relative_to(root).as_posix()
            try:
                info = path.lstat()
                if _linked(path) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    warnings.append(f"Skipped linked or special file: {rel}")
                    continue
                if not path.resolve(strict=True).is_relative_to(root):
                    warnings.append(f"Skipped path outside repository: {rel}")
                    continue
                if info.st_size > _MAX_FILE_SIZE:
                    warnings.append(f"Skipped large file: {rel}")
                    continue
                if total + info.st_size > _MAX_TOTAL_SIZE or count >= _MAX_FILES:
                    warnings.append("Repository index size limit reached")
                    return
                text = path.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeError, RuntimeError) as exc:
                warnings.append(f"{rel}: {type(exc).__name__}")
                continue
            total += info.st_size
            count += 1
            yield rel, text


@dataclass(slots=True)
class RepoIndex:
    files: dict[str, str] = field(default_factory=dict)
    symbols: list[Symbol] = field(default_factory=list)
    calls: list[Edge] = field(default_factory=list)
    imports: list[Edge] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    _references: list[tuple[str, dict]] = field(default_factory=list, repr=False)

    @classmethod
    def build(cls, root: Path) -> RepoIndex:
        root = Path(root)
        if _linked(root) or not root.is_dir():
            raise ValueError("Expected a repository directory, not a link")
        index = cls()
        modules = []
        for path, text in _sources(root.resolve(strict=True), index.warnings):
            index.files[path] = text
            try:
                module = Module(path, text)
            except (SyntaxError, ValueError, RecursionError) as exc:
                index.warnings.append(f"{path}:{getattr(exc, 'lineno', '?')} {type(exc).__name__}")
                continue
            modules.append(module)
            index.symbols.extend(module.symbols)
        index.imports, index.calls, index._references = link(modules)
        return index

    def as_dict(self) -> dict:
        """Serializable graph for the UI; source bodies stay out of the payload."""
        return {
            "files": list(self.files),
            "symbols": [asdict(symbol) for symbol in self.symbols],
            "calls": [asdict(edge) for edge in self.calls],
            "imports": [asdict(edge) for edge in self.imports],
            "warnings": self.warnings.copy(),
        }

    def slice(self, path: str, start: int, end: int) -> str:
        """Read one-based inclusive line numbers from the index snapshot."""
        if path not in self.files:
            raise ValueError("Path is not an indexed Python file")
        if start < 1 or end < start:
            raise ValueError("Expected 1 <= start <= end")
        return "\n".join(self.files[path].split("\n")[start - 1 : end])

    def refs(self, name: str) -> list[dict]:
        """Match by full symbol id, qualified name, short name or spelling at use."""
        result = []
        for spelling, ref in self._references:
            target = ref["symbol"]
            qual = (target.partition(":")[2] or target).partition("@")[0]
            if name in (spelling, target, qual, qual.rsplit(".", 1)[-1]):
                result.append(ref.copy())
        return sorted(result, key=lambda ref: (ref["path"], ref["line"], ref["column"]))

    def search(self, query: str, limit: int = 6, *, version: str = "v1") -> list[Symbol]:
        if limit <= 0:
            return []
        return rank(self.symbols, self.files, self.calls, query, version)[:limit]

    def repo_map(self, max_chars: int = 6000) -> str:
        """Compact signatures and local links. Never split a record at the budget."""
        by_file: dict[str, list[Symbol]] = defaultdict(list)
        imports: dict[str, list[str]] = defaultdict(list)
        calls: dict[str, list[str]] = defaultdict(list)
        for symbol in self.symbols:
            by_file[symbol.path].append(symbol)
        for edge in self.imports:
            imports[edge.source].append(edge.target)
        for edge in self.calls:
            calls[edge.source].append(edge.target)

        rows = []
        remaining = max_chars
        for path in self.files:
            cost = len(path) + bool(rows)
            if cost > remaining:
                continue
            rows.append(path)
            remaining -= cost
            records = []
            if imports[path]:
                records.append("  imports " + ", ".join(sorted(set(imports[path]))))
            for sym in by_file[path]:
                signature = sym.signature.replace(f" {sym.name}", f" {sym.qualname}", 1)
                row = f"  {sym.start}-{sym.end} {signature}"
                if calls[sym.id]:
                    row += " -> " + ", ".join(sorted(set(calls[sym.id])))
                records.append(row)
            for row in records:
                if len(row) + 1 <= remaining:
                    rows.append(row)
                    remaining -= len(row) + 1
        return "\n".join(rows)
