"""Exercise the same CLI entry point used for presentations and pipelines."""

from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend import __main__ as cli
from backend.benchmark.catalog import catalog, lookup
from backend.config import PROJECT, Settings
from backend.graph.types import Event

MARKER = "test-only-private-value"


def invoke(*args: str, answers: bytes = b"") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "backend", *args],
        cwd=PROJECT,
        env={
            **os.environ,
            "PYTHONIOENCODING": "ascii",
            "REPOPILOT_TRUSTED_REPOS": "",
            "REPOPILOT_API_KEY": MARKER,
        },
        input=answers,
        capture_output=True,
        check=False,
        timeout=35,
    )


def test_list_as_redirected_utf8():
    proc = invoke("--list")
    assert proc.returncode == 0
    text = proc.stdout.decode("utf-8")
    assert all(case.id in text and case.title in text for case, _ in catalog().values())
    assert MARKER not in text


def test_real_closed_stdout_is_quiet():
    with subprocess.Popen(
        [sys.executable, "-m", "backend", "--list"],
        cwd=PROJECT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as proc:
        proc.stdout.close()
        assert proc.wait(timeout=15) == 141
        assert proc.stderr.read() == b""


def test_reviewed_retries_export_only_the_winning_diff(tmp_path):
    target = tmp_path / "review.patch"
    _, root = lookup("021")
    file = root / "platform_slots.py"
    pristine = file.read_bytes()
    proc = invoke(
        "--case",
        "021",
        "--runner",
        "python",
        "--version",
        "v1",
        "--review",
        "--patch",
        str(target),
        answers=b"yes\ny\ny\n",
    )
    assert proc.returncode == 0, proc.stderr.decode()
    text = proc.stdout.decode()
    assert "pytest · 5 passed · 2 failed" in text
    assert "pytest · 7 passed · 0 failed" in text
    assert text.count("验证失败，已回滚") == 2
    assert text.count("GENERATE_DIFF") == 3
    assert "passed · python · 3 轮" in text
    assert MARKER not in text
    patch = target.read_bytes()
    assert b"+        if instant >= self.end:" in patch
    assert patch.count(b"--- a/") == 1 and b"\r" not in patch
    assert file.read_bytes() == pristine


@pytest.fixture
def project(monkeypatch, tmp_path):
    source = tmp_path / "example"
    source.mkdir()
    (source / "ledger.py").write_text(
        "def fits(total, cap):\n    return total < cap\n", encoding="utf-8"
    )
    (source / "test_ledger.py").write_text(
        "from ledger import fits\n"
        "def test_boundary():\n    assert fits(2, 2)\n"
        "def test_above():\n    assert not fits(3, 2)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(Settings, "read", lambda: Settings(trusted=(source.resolve(),)))
    return [
        "--path",
        str(source.resolve()),
        "--issue",
        "fits should accept the exact cap",
        "--runner",
        "python",
    ]


def test_trusted_project_does_not_prompt_or_modify_the_source(project, tmp_path, capsys):
    patch = tmp_path / "结果.diff"
    code = cli.main([*project, "--verbose", "--patch", str(patch)])
    assert code == 0
    assert "test_ledger.py::test_boundary" in capsys.readouterr().out
    assert "total <= cap" in patch.read_text(encoding="utf-8")
    assert "total < cap" in (Path(project[1]) / "ledger.py").read_text(encoding="utf-8")


def test_local_export_preserves_bom_and_windows_line_endings(project, tmp_path):
    source = Path(project[1]) / "ledger.py"
    pristine = b"\xef\xbb\xbfdef fits(total, cap):\r\n    return total < cap\r\n"
    source.write_bytes(pristine)
    patch = tmp_path / "windows.patch"
    assert cli.main([*project, "--patch", str(patch)]) == 0
    exported = patch.read_bytes()
    assert b" \xef\xbb\xbfdef fits(total, cap):\r\n" in exported
    assert b"+    return total <= cap\r\n" in exported
    assert source.read_bytes() == pristine


@pytest.mark.parametrize("input_text", ["", "N\n"])
def test_rejection_and_eof_fail_closed(project, tmp_path, monkeypatch, input_text, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(input_text))
    output = tmp_path / "denied.diff"
    assert cli.main([*project, "--review", "--patch", str(output)]) == 3
    text = capsys.readouterr().out
    assert "rejected" in text and "APPLY_AND_VERIFY" not in text
    assert not output.exists()


def test_failed_attempt_does_not_create_a_patch(project, tmp_path):
    patch = tmp_path / "failed.patch"
    assert (
        cli.main(
            [
                "--case",
                "021",
                "--strategy",
                "SingleShot-AST",
                "--version",
                "v1",
                "--runner",
                "python",
                "--patch",
                str(patch),
            ]
        )
        == 1
    )
    assert not patch.exists()


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["--list", "--case", "001"],
        ["--case", "999"],
        ["--case", MARKER],
        ["--path", MARKER],
        ["--path", MARKER, "--issue", "do not reveal me"],
        ["--case", "001", "--engine", "remote"],
        ["--case", "001", "--strategy", MARKER],
        ["--case", "001", "--runner", MARKER],
        ["--case", "001", "--unknown", MARKER],
    ],
)
def test_invalid_inputs_never_echo_secrets(project, args, capsys):
    assert cli.main(args) == 2
    output = capsys.readouterr()
    assert output.err
    assert MARKER not in output.err + output.out


@pytest.mark.parametrize(
    "name",
    [
        "example/change.patch",
        "example/../example/aliased.diff",
        "missing/change.patch",
        "out.py",
        "out.txt:record.diff",
    ],
)
def test_preflight_blocks_invalid_target_before_testing(project, tmp_path, name, capsys):
    target = tmp_path / name
    assert cli.main([*project, "--patch", str(target)]) == 2
    assert "INDEX_REPO" not in capsys.readouterr().out
    assert not target.exists()


def test_existing_file_and_racing_creator_are_preserved(project, tmp_path, monkeypatch):
    existing = tmp_path / "exists.patch"
    existing.write_bytes(b"keep")
    assert cli.main([*project, "--patch", str(existing)]) == 2
    assert existing.read_bytes() == b"keep"

    original = cli.run_repair
    raced = tmp_path / "racing.patch"

    def during_run(*args, **kwargs):
        raced.write_bytes(b"created elsewhere")
        return original(*args, **kwargs)

    monkeypatch.setattr(cli, "run_repair", during_run)
    assert cli.main([*project, "--patch", str(raced)]) == 4
    assert raced.read_bytes() == b"created elsewhere"


@pytest.mark.parametrize(
    ("failure", "exit_code"),
    [
        (KeyboardInterrupt(), 130),
        (BrokenPipeError(), 141),
        (RuntimeError(MARKER), 4),
    ],
)
def test_status_and_redaction(monkeypatch, failure, exit_code, capsys):
    monkeypatch.setattr(Settings, "read", lambda: Settings(api_key=MARKER))

    def simulate(request, *, emit, **kwargs):
        assert request.engine == "remote"
        emit(
            Event(
                seq=1,
                node="GENERATE_DIFF",
                kind="info",
                attempt=1,
                message="",
                elapsed_ms=1,
                data={"diff": "\x1b[31m" + MARKER + "\u202e"},
            )
        )
        raise failure

    monkeypatch.setattr(cli, "run_repair", simulate)
    assert cli.main(["--case", "001", "--engine", "remote"]) == exit_code
    out = capsys.readouterr()
    assert MARKER not in out.err + out.out and "Traceback" not in out.err
    assert "[已隐藏]" in out.out
    assert "\x1b" not in out.out and "\u202e" not in out.out
