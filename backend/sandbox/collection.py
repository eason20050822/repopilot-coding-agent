"""Read only pytest's module, class and function naming rules from a snapshot."""

from __future__ import annotations

import re
import shlex
import stat
import sys
from pathlib import Path, PurePosixPath

import iniconfig


def production(path: str) -> bool:
    """Also filter conventional suites when a project specifies custom globs."""
    p = PurePosixPath(path.lower())
    return not (
        {"test", "tests"} & set(p.parts)
        or p.name.startswith("test_")
        or p.name.endswith(("_test.py", "_tests.py"))
        or p.name in {"test.py", "tests.py", "conftest.py"}
    )


if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

# First matching config wins, including empty dedicated pytest files.
_CONFIGS = (
    "pytest.toml",
    ".pytest.toml",
    "pytest.ini",
    ".pytest.ini",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
)
_OPTIONS = ("python_files", "python_classes", "python_functions")
_GLOB = re.compile(r"(?!-)(?:[\w.*?-]|\[!?[\w.-]+\])+")
_MAX_OPTION = 4096


def _config(path: Path) -> tuple[dict | None, bool]:
    """Return the active section and whether native TOML lists are required."""
    if path.suffix != ".toml":
        sections = iniconfig.IniConfig(str(path)).sections
        if path.name == "setup.cfg":
            if "pytest" in sections and "tool:pytest" not in sections:
                raise ValueError("setup.cfg requires [tool:pytest] instead of [pytest]")
            return sections.get("tool:pytest"), False
        return sections.get("pytest", None if path.name == "tox.ini" else {}), False

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if path.name != "pyproject.toml":
        if "pytest" not in data and any(not isinstance(v, dict) for v in data.values()):
            raise ValueError(f"{path.name} requires a [pytest] section")
        return data.get("pytest", {}), True
    options = data.get("tool", {}).get("pytest", {})
    if not isinstance(options, dict):
        raise ValueError("pyproject.toml requires a [tool.pytest] table")
    ini = options.pop("ini_options", None)
    if options and ini:
        raise ValueError("pyproject.toml mixes [tool.pytest] and [tool.pytest.ini_options]")
    return (options, True) if options else (ini, False)


def _patterns(name: str, key: str, value: object, native: bool) -> tuple[str, ...]:
    if isinstance(value, str) and len(value) > _MAX_OPTION:
        raise ValueError(f"{name} {key} exceeds {_MAX_OPTION} characters")
    if isinstance(value, str) and not native and "\\" not in value:
        try:
            value = shlex.split(value)
        except ValueError:
            raise ValueError(f"{name} {key} contains invalid quoting") from None
    if not isinstance(value, list) or not value:
        raise ValueError(f"{name} {key} requires a non-empty list of name patterns")
    remaining = _MAX_OPTION + 1
    for pattern in value:
        if (
            not isinstance(pattern, str)
            or len(pattern) > 255
            or ".." in pattern
            or pattern == "."
            or not _GLOB.fullmatch(pattern)
        ):
            raise ValueError(
                f"{name} {key} requires a name glob of at most 255 characters, no paths or flags"
            )
        remaining -= len(pattern) + 1
        if remaining < 0:
            raise ValueError(f"{name} {key} exceeds {_MAX_OPTION} characters")
    return tuple(value)


def collection_settings(root: Path) -> dict[str, tuple[str, ...]]:
    """Return only safe patterns for the sandbox-generated pytest.ini."""
    for name in _CONFIGS:
        path = root / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink > 1
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(f"{name} must be a regular file without links")
        try:
            section, native = _config(path)
        except (AttributeError, UnicodeError, tomllib.TOMLDecodeError, iniconfig.ParseError):
            raise ValueError(f"Cannot parse pytest configuration in {name}") from None
        if section is None:
            continue
        if not isinstance(section, dict):
            raise ValueError(f"{name} requires a pytest configuration table")
        return {
            key: _patterns(name, key, section[key], native) for key in _OPTIONS if key in section
        }
    return {}


def test_file_patterns(root: Path) -> tuple[str, ...]:
    """Explicit module globs to exclude from repair targets, in addition to default tests."""
    return collection_settings(root).get("python_files", ())
