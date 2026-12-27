"""Bind a solver revision and a later held-out corpus without changing either."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from backend.config import PROJECT

HERE = Path(__file__).resolve().parent
LOCK = HERE / "v3_freeze.json"
SEAL = HERE / "blind_manifest.json"
FOLDERS = ("backend/engine", "backend/indexer", "backend/sandbox", "backend/graph")
FILES = (
    "backend/__init__.py",
    "backend/config.py",
    "backend/benchmark/__init__.py",
    "backend/benchmark/catalog.py",
    "backend/benchmark/metrics.py",
    "backend/benchmark/run_swe_eval.py",
    "backend/benchmark/freeze.py",
    "requirements.txt",
    "docs/V3_PROTOCOL.md",
)


def manifest(paths: list[Path], root: Path = PROJECT) -> dict:
    pairs = {}
    digest = hashlib.sha256()
    for path in sorted(paths, key=lambda p: p.relative_to(root).as_posix()):
        name = path.relative_to(root).as_posix()
        if not path.is_file() or path.is_symlink() or name in pairs:
            raise ValueError(f"Expected unique regular file {name}")
        blob = path.read_bytes().replace(b"\r\n", b"\n")
        pairs[name] = hashlib.sha256(blob).hexdigest()
        digest.update(name.encode("utf-8") + b"\0" + pairs[name].encode() + b"\n")
    if not pairs:
        raise ValueError("Cannot seal an empty file set")
    return {"sha256": digest.hexdigest(), "files": pairs}


def solver_manifest(root: Path = PROJECT) -> dict:
    files = [root / name for name in FILES]
    files += [path for folder in FOLDERS for path in (root / folder).rglob("*.py")]
    return manifest(files, root)


def verify_solver(root: Path = PROJECT) -> str:
    expected = json.loads((root / LOCK.relative_to(PROJECT)).read_bytes())
    current = solver_manifest(root)
    if current != expected:
        paths = sorted(set(current["files"]) | set(expected["files"]))
        changed = [p for p in paths if current["files"].get(p) != expected["files"].get(p)]
        raise RuntimeError(f"v3 solver differs from its freeze: {changed[:8]}")
    return current["sha256"]


def blind_manifest(root: Path = PROJECT) -> dict:
    base = root / "backend/benchmark"
    paths = [
        p
        for directory in ("blind_repos", "blind_locations")
        for p in (base / directory).rglob("*")
        if p.is_file()
        and "__pycache__" not in p.parts
        and ".pytest_cache" not in p.parts
        and p.suffix != ".pyc"
    ]
    paths += [base / "acceptance" / f"test_{n:03d}.py" for n in range(41, 71)]
    return manifest(paths, root)


def verify_suite(root: Path = PROJECT) -> dict:
    solver = verify_solver(root)
    saved = json.loads((root / SEAL.relative_to(PROJECT)).read_bytes())
    current = blind_manifest(root)
    if current != saved["corpus"] or solver != saved["solver_sha256"]:
        raise RuntimeError("Blind evidence or frozen solver does not match the registered manifest")
    return {
        "solver_sha256": solver,
        "blind_sha256": current["sha256"],
        "freeze_commit": saved["freeze_commit"],
    }
