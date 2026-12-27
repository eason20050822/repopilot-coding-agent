"""A read-only repository snapshot. File names provided by clients are never opened."""

from __future__ import annotations

import os
import stat
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path

from backend.sandbox.collection import production, test_file_patterns

from .analysis import Edge, IndexLimitError, Module, Symbol, link
from .ranking import rank

_IGNORE = {"__pycache__", "env", "venv", "node_modules", "dist", "build", "site-packages"}
_MAX_FILE_SIZE = 1_048_576
_MAX_TOTAL_SIZE = 16 * _MAX_FILE_SIZE
_MAX_FILES = 2_000
_MAX_DIRECTORIES = 4_096
_MAX_ENTRIES = 60_000
_MAX_DEPTH = 64
_MAX_MODULE_NODES = 100_000
_MAX_TOTAL_NODES = 500_000


def _linked(path: Path) -> bool:
    info = path.lstat()
    # Junctions can point outside the tree on Windows even when is_symlink() is false.
    attrs = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _python_paths(root: Path, warnings: list[str]) -> Iterator[Path]:
    """Bound the walk even in a deep tree or a directory full of non-Python files."""
    pending = [(root, 0)]
    folders = entries = 0
    while pending:
        folder, depth = pending.pop()
        folders += 1
        if folders > _MAX_DIRECTORIES:
            warnings.append("Directory index limit reached")
            return
        files: list[Path] = []
        dirs: list[Path] = []
        try:
            if _linked(folder):
                continue
            with os.scandir(folder) as items:
                for item in items:
                    entries += 1
                    if entries > _MAX_ENTRIES:
                        warnings.append("Directory entry limit reached")
                        return
                    if item.name.startswith(".") or not item.name.isprintable():
                        continue
                    if item.is_dir(follow_symlinks=False):
                        if item.name.casefold() not in _IGNORE:
                            dirs.append(Path(item.path))
                    elif item.name.endswith(".py"):
                        files.append(Path(item.path))
        except OSError:
            warnings.append(f"Unreadable directory: {folder.relative_to(root).as_posix()}")
            continue
        yield from sorted(files, key=lambda p: p.name)
        if dirs and depth >= _MAX_DEPTH:
            warnings.append(f"Depth limit reached: {folder.relative_to(root).as_posix()}")
            continue
        for path in sorted(dirs, key=lambda p: p.name, reverse=True):
            pending.append((path, depth + 1))


def _sources(root: Path, warnings: list[str]) -> Iterator[tuple[str, str]]:
    total = count = 0
    for path in _python_paths(root, warnings):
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
    _project_tests: set[str] = field(default_factory=set, repr=False)

    @property
    def candidate_files(self) -> dict[str, str]:
        """Keep custom test suites visible in the graph and out of patch generation."""
        return {k: v for k, v in self.files.items() if k not in self._project_tests}

    @classmethod
    def build(cls, root: Path, *, version: str = "v2") -> RepoIndex:
        if version not in {"v1", "v2", "v3"}:
            raise ValueError("Unknown index version")
        root = Path(root)
        if not root.is_dir() or _linked(root):
            raise ValueError("Expected a repository directory, not a link")
        index = cls()
        patterns = test_file_patterns(root)
        modules = []
        remaining = _MAX_TOTAL_NODES
        for path, text in _sources(root.resolve(strict=True), index.warnings):
            index.files[path] = text
            if (version == "v3" and not production(path)) or any(
                Path(path).match(pattern) for pattern in patterns
            ):
                index._project_tests.add(path)
            try:
                module = Module(
                    path, text, version=version, node_limit=min(_MAX_MODULE_NODES, remaining)
                )
            except IndexLimitError:
                index.warnings.append(f"{path}: AST node budget exceeded")
                if remaining <= _MAX_MODULE_NODES:
                    break
                continue
            except (SyntaxError, ValueError, RecursionError) as exc:
                index.warnings.append(f"{path}:{getattr(exc, 'lineno', '?')} {type(exc).__name__}")
                continue
            modules.append(module)
            remaining -= module.node_count
            index.symbols.extend(module.symbols)
        index.imports, index.calls, index._references = link(modules)
        if version == "v3" and index._project_tests:
            # A suite may import a shadowing module or re-export a symbol. Keep
            # its graph edges for display only and relink all production callers
            # without using test scopes to resolve their targets.
            source_modules = [m for m in modules if m.path not in index._project_tests]
            _, calls, _ = link(source_modules)
            from_tests = [
                edge
                for edge in index.calls
                if edge.source.partition(":")[0] in index._project_tests
            ]
            index.calls = sorted([*calls, *from_tests])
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
