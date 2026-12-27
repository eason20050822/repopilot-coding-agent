"""Additional copy, execution and log boundaries using disposable local projects."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.sandbox import SandboxError, Workspace, resolve_path
from backend.sandbox.patch import PatchError, apply_diff, make_diff


@pytest.mark.parametrize(
    "name",
    [
        "src/missing/../other.py",
        r"src\folder/..\other.py",
        r"src\\double.py",
        "src/CONIN$.py",
        "src/ConOut$.py",
        "src/com¹.py",
        "src/LpT² .txt.py",
        "src/NUL .py",
        "src/script\r\n.py",
        "src/dir./value.py",
    ],
)
def test_missing_components_and_device_names_fail_before_io(tmp_path, name):
    (tmp_path / "src").mkdir()
    with pytest.raises(SandboxError):
        resolve_path(tmp_path, name)
    with pytest.raises(PatchError):
        make_diff(name, "# module\nn = 0\n", "# module\nn = 1\n")
    assert not list((tmp_path / "src").iterdir())


@pytest.mark.parametrize(
    "command",
    [
        ["pytest\n"],
        ["pytest", "-k", "subset"],
        ["pytest", "--collect-only"],
        ["pytest", "--rootdir=."],
        ["pytest", "-c", "local.ini"],
        ["pytest.exe"],
        ["./pytest"],
    ],
)
def test_noncanonical_commands_never_reach_the_runner(tmp_path, command, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("An unsupported invocation was forwarded to the worker")

    with Workspace(tmp_path) as ws:
        monkeypatch.setattr(ws, "run_pytest", unexpected)
        with pytest.raises(SandboxError, match="Command blocked"):
            ws.run(command)


def test_budget_is_cumulative_and_cleanup_allows_retry(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "payload").write_bytes(b"x" * 131_073)
    (tmp_path / "notes").write_bytes(b"123")
    # Cache files must never crowd legitimate input out of the budget.
    (tmp_path / "obsolete.pyc").write_bytes(b"stale bytecode")
    ws = Workspace(tmp_path, max_files=3, max_bytes=131_075)
    with pytest.raises(SandboxError, match="byte limit"), ws:
        pytest.fail("per-file accounting missed the cumulative byte limit")
    assert not ws.root.parent.exists()
    (tmp_path / "notes").write_bytes(b"12")
    with ws:
        assert ws.resolve("notes").read_bytes() == b"12"
        assert not ws.resolve("obsolete.pyc").exists()
        with pytest.raises(SandboxError, match="already open"), ws:
            pytest.fail("a nested context would replace the active workspace")
        assert ws.resolve("src/payload").stat().st_size == 131_073
    assert not ws.root.parent.exists()
    with pytest.raises(SandboxError, match="entry limit"), Workspace(tmp_path, max_files=2):
        pytest.fail("directories count towards the entry budget")


def test_nested_hard_link_stops_snapshot_and_cleans_partial_copy(tmp_path):
    source = tmp_path / "repo"
    nested = source / "fixtures"
    nested.mkdir(parents=True)
    (source / "main.py").write_bytes(b"pass\n")
    original = tmp_path / "original"
    original.write_bytes(b"owned by test")
    (nested / "sample.txt").hardlink_to(original)
    ws = Workspace(source)
    with pytest.raises(SandboxError, match="Hard link"), ws:
        pytest.fail("a nested linked file was copied")
    assert not ws.root.parent.exists()
    assert original.read_bytes() == b"owned by test"


def test_nested_caches_and_local_configuration_are_not_project_inputs(tmp_path):
    src = tmp_path / "module"
    src.mkdir()
    for directory in (".venv310", ".Venv-py", "venv3.12", ".aws", ".cache", ".hypothesis"):
        path = src / directory
        path.mkdir()
        (path / "discard").write_bytes(b"not project input")
    for name in (".ENV.test", ".env-local", ".envrc", ".npmrc", "cert.PFX", "local.env"):
        (src / name).write_bytes(b"not project input")
    for name in ("venv_config.py", "environment.py"):
        (src / name).write_bytes(b"pass\n")
    with Workspace(tmp_path, max_files=3, max_bytes=10) as ws:
        assert {p.name for p in ws.resolve("module").iterdir()} == {
            "environment.py",
            "venv_config.py",
        }


def test_identical_import_names_and_crlf_survive_parallel_runs(tmp_path):
    code = "# coding: utf-8\r\nVALUE = '原始值'\r\n"
    source = tmp_path / "module_name.py"
    source.write_bytes(code.encode())
    (tmp_path / "test_value.py").write_text(
        """from pathlib import Path
from module_name import VALUE

def test_visible_value():
    assert VALUE == Path("expected.txt").read_text(encoding="utf-8")
    assert not Path("generated.txt").exists()
    Path("generated.txt").write_text("local")
""",
        encoding="utf-8",
    )

    def verify(label: str):
        with Workspace(tmp_path) as ws:
            ws.resolve("expected.txt").write_bytes(label.encode())
            updated = code.replace("原始值", label)
            receipt = apply_diff(ws.root, make_diff(source.name, code, updated))
            assert ws.resolve(source.name).read_bytes() == updated.encode()
            result = ws.run_pytest()
            assert result.passed == ["test_value.py::test_visible_value"], result.output
            assert result.returncode == 0 and not ws.resolve("generated.txt").exists()
            receipt.rollback()
            assert ws.resolve(source.name).read_bytes() == code.encode()
            return ws.root

    with ThreadPoolExecutor(max_workers=2) as pool:
        roots = list(pool.map(verify, ["左侧", "右侧"]))
    assert roots[0] != roots[1] and not any(p.exists() for p in roots)
    assert source.read_bytes() == code.encode()
    assert not (tmp_path / "expected.txt").exists()


@pytest.mark.parametrize("collision", ["directory", "file"])
def test_scratch_is_reserved_and_never_reused(tmp_path, collision):
    stale = tmp_path / ".pytest-scratch"
    if collision == "directory":
        stale.mkdir()
        stale = stale / "previous-run.txt"
    stale.write_bytes(b"old run")
    (tmp_path / "test_home.py").write_text(
        """import os
from pathlib import Path

def test_fresh_home():
    home = Path.home()
    assert home.is_relative_to(Path.cwd())
    assert not (home / "previous-run.txt").exists()
    for key in ("TEMP", "TMP", "TMPDIR", "APPDATA", "LOCALAPPDATA"):
        assert Path(os.environ[key]) == home
    (home / "previous-run.txt").write_bytes(b"new run")
"""
    )
    with Workspace(tmp_path) as ws:
        assert not ws.resolve(".pytest-scratch").exists()
        for _ in range(2):
            result = ws.run_pytest()
            assert result.returncode == 0, result.output
    assert stale.read_bytes() == b"old run"


def test_project_metadata_and_external_directory_creation_are_protected(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    protected = tmp_path / "outside"
    protected.mkdir()
    record = protected / "before.txt"
    record.write_bytes(b"before")
    timestamp = record.stat().st_mtime_ns
    (repo / "test_paths.py").write_text(
        f"""import os
from pathlib import Path
import pytest

def test_paths():
    outside = Path({str(protected)!r})
    cwd = Path.cwd()
    with pytest.raises(PermissionError, match="outside workspace"):
        (outside / "generated").mkdir()
    with pytest.raises(PermissionError, match="outside workspace"):
        os.utime(outside / "before.txt", (0, 0))
    with pytest.raises(PermissionError, match="outside workspace"):
        os.chdir(outside)
    assert Path.cwd() == cwd
    (cwd / "generated").mkdir()
""",
        encoding="utf-8",
    )
    with Workspace(repo) as ws:
        result = ws.run_pytest()
        assert result.returncode == 0, result.output
        assert not ws.resolve("generated").exists()
    assert list(protected.iterdir()) == [record]
    assert record.stat().st_mtime_ns == timestamp


def test_non_ascii_log_is_not_corrupted_at_pipe_read_boundary(tmp_path):
    # UTF-8: a single code point can cross a pipe reader's 4096-byte boundary.
    (tmp_path / "test_log.py").write_text(
        "def test_log():\n    print('界' * 1900)\n    assert False\n", encoding="utf-8"
    )
    messages: list[str] = []
    with Workspace(tmp_path) as ws:
        result = ws.run_pytest(on_line=messages.append)
    assert result.failed == ["test_log.py::test_log"]
    assert "界" * 1900 in result.output
    assert "界" * 1900 in "".join(messages)


@pytest.mark.parametrize("character", ["-", "界"])
def test_log_budget_does_not_change_structured_outcomes(tmp_path, character):
    (tmp_path / "test_loud.py").write_text(
        f"""def test_first():
    print("first-message")
    for i in range(1800):
        print("line", i, {character!r} * 55)
    assert False

def test_second():
    assert True
""",
        encoding="utf-8",
    )
    messages: list[str] = []
    with Workspace(tmp_path) as ws:
        result = ws.run_pytest(on_line=messages.append)
    assert result.returncode == 1
    assert result.failed == ["test_loud.py::test_first"]
    assert result.passed == ["test_loud.py::test_second"]
    assert 0 < len("".join(messages).encode()) <= 64 * 1024
    assert len(result.output.encode()) <= 64 * 1024 + 64
    assert "truncated" in result.output and "line 1799" in result.output
    assert "first-message\n" not in result.output


def test_timeout_is_local_to_one_invocation(tmp_path):
    trigger = tmp_path / "pause"
    trigger.touch()
    (tmp_path / "test_wait.py").write_text(
        """import time
from pathlib import Path

def test_wait():
    if Path("pause").exists():
        time.sleep(30)
"""
    )
    with Workspace(tmp_path) as ws:
        first = ws.run_pytest(timeout=0.5)
        assert first.timed_out and first.returncode == 124
        ws.resolve("pause").unlink()
        second = ws.run_pytest()
        assert not second.timed_out and second.returncode == 0, second.output
        assert second.passed == ["test_wait.py::test_wait"]
    assert trigger.is_file()


def test_timeout_is_a_number_not_a_boolean(tmp_path):
    with Workspace(tmp_path) as ws, pytest.raises(SandboxError, match="Timeout"):
        ws.run_pytest(timeout=True)
