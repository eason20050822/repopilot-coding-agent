"""Exercise the real subprocess boundary, including failed and interrupted tests."""

import os
import subprocess
import time

import pytest

from backend.sandbox import SandboxError, Workspace, resolve_path


@pytest.mark.parametrize(
    "name",
    [
        "",
        ".",
        "..",
        "../escape.py",
        r"safe\..\escape.py",
        "/etc/passwd",
        r"C:\temp\x.py",
        r"C:drive.py",
        r"\\shared\file",
        r"\\?\C:\escape.py",
        "code.py:hidden",
        "name. /file.py",
        "aux.py",
        "foo/COM3.txt",
        "file\x00.txt",
    ],
)
def test_unsafe_paths_do_not_resolve(tmp_path, name):
    with pytest.raises(SandboxError):
        resolve_path(tmp_path, name)


def test_snapshot_discard_and_secret_exclusions(tmp_path):
    (tmp_path / "src").mkdir()
    source = tmp_path / "src" / "a.py"
    source.write_text("value = 1")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".env.local").write_text("secret")
    (tmp_path / "cert.pem").write_text("key")
    with Workspace(tmp_path) as ws:
        assert {p.name for p in ws.root.iterdir()} == {"src"}
        assert ws.resolve("src/a.py").read_text() == "value = 1"
        ws.resolve(r"src\a.py").write_text("value = 2")
        assert source.read_text() == "value = 1"
        ws.resolve("src/new.py").touch()
    assert not ws.root.exists()
    assert not (tmp_path / "src" / "new.py").exists()
    with pytest.raises(SandboxError):
        ws.run_pytest()


def test_snapshot_limits(tmp_path):
    (tmp_path / "readme.txt").write_bytes(b"1234567")
    with pytest.raises(SandboxError, match="entry limit"), Workspace(tmp_path, max_files=0):
        pytest.fail("copy should have failed")
    with pytest.raises(SandboxError, match="byte limit"), Workspace(tmp_path, max_bytes=6):
        pytest.fail("copy should have failed")


def test_link_and_junction_rejected(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    outside = tmp_path / "private"
    outside.mkdir()
    link = source / "nested"
    if os.name == "nt":
        # Junctions work without the Windows developer-mode symlink permission.
        subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "New-Item -ItemType Junction -Path nested -Target (Resolve-Path ../private).Path",
            ],
            cwd=source,
            check=True,
            capture_output=True,
        )
    else:
        link.symlink_to(outside, target_is_directory=True)
    assert link.is_dir()
    with pytest.raises(SandboxError, match="Link"):
        resolve_path(source, "nested/secret.txt")
    with pytest.raises(SandboxError, match="Link"), Workspace(source):
        pytest.fail("must not copy a link")


def test_hard_link_rejected(tmp_path):
    target = tmp_path / "private.txt"
    target.touch()
    link = tmp_path / "indirect.txt"
    link.hardlink_to(target)
    with pytest.raises(SandboxError, match="Hard link"):
        resolve_path(tmp_path, link.name)


def test_no_user_controlled_commands_or_test_args(tmp_path):
    with Workspace(tmp_path) as ws:
        for command in (
            ["pytest", "--help"],
            ["pytest", "-p", "plugin"],
            ["pytest && echo bad"],
            ["python", "-c", "print('x')"],
            [],
        ):
            with pytest.raises(SandboxError, match="Command blocked"):
                ws.run(command)
        for timeout in [0, -1, float("inf"), float("nan"), 301]:
            with pytest.raises(SandboxError, match="Timeout"):
                ws.run_pytest(timeout)


def test_real_pytest_ids_traceback_and_sse(tmp_path):
    (tmp_path / "test_math.py").write_text(
        """import pytest

@pytest.mark.parametrize("n", [0, 1])
def test_is_zero(n):
    assert n == 0

def test_deferred():
    pytest.skip()
"""
    )
    lines = []
    with Workspace(tmp_path) as ws:
        result = ws.run(["pytest"], on_line=lines.append)
    assert result.returncode == 1, result.output
    assert result.passed == ["test_math.py::test_is_zero[0]"]
    assert result.failed == ["test_math.py::test_is_zero[1]"]
    assert result.as_dict()["skipped"] == ["test_math.py::test_deferred"]
    assert "test_math.py:5: in test_is_zero" in result.output
    assert any("PASSED" in line for line in lines)
    assert any("FAILED" in line for line in lines)
    assert result.duration_ms > 0


def test_source_env_and_config_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("REPOTEST_FAKE_API_KEY", "private")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--bogus")
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --bogus")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "logic.py").write_text("VALUE = 1")
    (tmp_path / "test_isolation.py").write_text(
        """import asyncio
import os
from pathlib import Path
from logic import VALUE

def test_isolation(tmp_path):
    assert VALUE == 1
    assert "REPOTEST_FAKE_API_KEY" not in os.environ
    assert os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
    assert not Path("output").exists()
    assert tmp_path.is_relative_to(Path.cwd())
    Path("output").touch()
    Path("src/logic.py").write_text("VALUE = 0")
    asyncio.run(asyncio.sleep(0))
"""
    )
    with Workspace(tmp_path) as ws:
        for _ in range(2):
            result = ws.run_pytest()
            assert result.returncode == 0, result.output
        assert not ws.resolve("output").exists()
        assert ws.resolve("src/logic.py").read_text() == "VALUE = 1"


def test_audit_hook_blocks_writes_and_external_commands(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    marker = tmp_path / "protected.txt"
    marker.write_text("original")
    (repo / "test_guard.py").write_text(
        f"""import os, subprocess, socket, sys, pytest
from pathlib import Path

def test_guard():
    outside = Path({str(marker)!r})
    with pytest.raises(PermissionError, match="outside workspace"):
        outside.write_text("replaced")
    with pytest.raises(PermissionError, match="outside workspace"):
        Path("../outside.txt").touch()
    with pytest.raises(PermissionError, match="outside workspace"):
        outside.unlink()
    with pytest.raises(PermissionError, match="outside workspace"):
        Path(__file__).replace(outside)
    with pytest.raises(PermissionError, match="blocked"):
        os.system("echo not-allowed")
    with pytest.raises(PermissionError, match="blocked"):
        subprocess.run([sys.executable, "--version"])
    with pytest.raises(PermissionError, match="blocked"):
        socket.getaddrinfo("localhost", 80)
    with socket.socket() as sock, pytest.raises(PermissionError, match="blocked"):
        sock.bind(("127.0.0.1", 0))
""",
        encoding="utf-8",
    )
    with Workspace(repo) as ws:
        result = ws.run_pytest()
    assert result.returncode == 0, result.output
    assert marker.read_text() == "original"


def test_teardown_failure_overrides_passed_call(tmp_path):
    (tmp_path / "test_bad.py").write_text(
        """import pytest
@pytest.fixture
def broken():
    yield "ok"
    raise RuntimeError("teardown")

def test_ok(broken):
    assert broken == "ok"
"""
    )
    with Workspace(tmp_path) as ws:
        result = ws.run_pytest()
    assert result.failed == ["test_bad.py::test_ok"], result.output
    assert not result.passed


def test_syntax_error_is_reported_at_collection(tmp_path):
    (tmp_path / "test_bad.py").write_text("def invalid(:\n")
    with Workspace(tmp_path) as ws:
        result = ws.run_pytest()
    assert result.returncode != 0
    assert result.failed == ["test_bad.py"]
    assert "SyntaxError" in result.output


def test_log_cap_preserves_failure_tail_when_client_disconnects(tmp_path):
    (tmp_path / "test_loud.py").write_text(
        "def test_loud():\n    print('X'*100_000)\n    assert False\n"
    )

    def disconnected(_line):
        raise BrokenPipeError()

    with Workspace(tmp_path) as ws:
        result = ws.run_pytest(on_line=disconnected)
    assert result.returncode == 1, result.output[-500:]
    assert "truncated" in result.output
    assert "1 failed" in result.output
    assert len(result.output) <= 65536 + 64


def test_slow_output_sink_must_finish_before_returning(tmp_path):
    # A local SQLite commit can outlive a short pytest process. Pausing once
    # past the old two-second join reproduces a callback racing a closed pipe.
    (tmp_path / "test_small.py").write_text("def test_small():\n    assert True\n")
    messages = []

    def slow_sink(line):
        if not messages:
            time.sleep(2.6)
        messages.append(line)

    with Workspace(tmp_path) as ws:
        result = ws.run_pytest(timeout=10, on_line=slow_sink)
    assert result.returncode == 0
    assert "1 passed" in result.output
    assert messages == result.output.splitlines()


def test_infinite_loop_is_terminated_and_cleaned_up(tmp_path):
    (tmp_path / "test_stuck.py").write_text("def test_spin():\n    while True:\n        pass\n")
    start = time.monotonic()
    with Workspace(tmp_path) as ws:
        result = ws.run_pytest(timeout=1)
    assert result.timed_out and result.returncode == 124
    assert "timeout" in result.output
    assert not ws.root.exists()
    assert time.monotonic() - start < 8
