"""Isolated subprocess entrypoint. This guardrail is not an OS security boundary."""

from __future__ import annotations

import json
import os
import socket
import sys
from pathlib import Path
from typing import TextIO

import pytest

_BLOCK = {
    "os.system",
    "os.exec",
    "os.fork",
    "os.forkpty",
    "os.posix_spawn",
    "os.spawn",
    "os.startfile",
    "os.kill",
    "os.killpg",
    "subprocess.Popen",
    "_winapi.CreateProcess",
    "os.link",
    "os.symlink",
    "socket.connect",
    "socket.bind",
    "socket.getaddrinfo",
    "socket.gethostbyname",
    "socket.sendto",
    "socket.sendmsg",
    "winreg.CreateKey",
    "winreg.SetValue",
    "winreg.DeleteKey",
    "winreg.DeleteValue",
}
_MUTATE = {
    "os.chdir",
    "os.chmod",
    "os.chown",
    "os.mkdir",
    "os.remove",
    "os.rmdir",
    "os.truncate",
    "os.utime",
    "os.setxattr",
    "os.removexattr",
}
_WRITE = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC


def install_guard(root: Path) -> None:
    devnull = Path(os.devnull).resolve()
    # On Windows asyncio's wake-up pipe is a pair of loopback sockets. Permit
    # only the stdlib socketpair implementation, never arbitrary localhost I/O.
    pair_code = getattr(socket.socketpair, "__code__", None)

    def check(path: object, *, allow_null: bool = False) -> None:
        if isinstance(path, int):  # Existing descriptors include pytest capture streams.
            return
        target = Path(os.fsdecode(path)).resolve()
        if not (allow_null and target == devnull) and not target.is_relative_to(root):
            raise PermissionError(f"[sandbox] outside workspace: {path!r}")

    def audit(event: str, args: tuple) -> None:
        if (
            os.name == "nt"
            and event in {"socket.bind", "socket.connect"}
            and sys._getframe(1).f_code is pair_code
            and args[1][0] in {"127.0.0.1", "::1"}
        ):
            return
        if event in _BLOCK:
            raise PermissionError(f"[sandbox] blocked: {event}")
        if event == "open" and args[2] & _WRITE:
            check(args[0], allow_null=True)
        elif event in _MUTATE:
            check(args[0])
        elif event == "os.rename":
            check(args[0])
            check(args[1])

    sys.addaudithook(audit)


class Results:
    def __init__(self, output: TextIO):
        self.output = output

    def record(self, report: pytest.TestReport | pytest.CollectReport) -> None:
        self.output.write(json.dumps([report.nodeid, report.outcome]) + "\n")
        self.output.flush()

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "call" or not report.passed:
            self.record(report)

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if report.failed or report.skipped:
            self.record(report)


def main() -> int:
    root = Path.cwd().resolve()
    # The trusted launcher provides this control directory. Never derive it from
    # project metadata. Open the report before installing the write guard.
    with (root.parent / "nodes.jsonl").open("x", encoding="utf-8") as stream:
        install_guard(root)
        sys.path.insert(0, str(root))
        if (root / "src").is_dir():
            sys.path.insert(1, str(root / "src"))
        return pytest.main(
            [
                "-vv",
                "--tb=short",
                "--no-header",
                "--color=no",
                "-p",
                "no:cacheprovider",
                "-c",
                str(root.parent / "pytest.ini"),
                f"--rootdir={root}",
                f"--confcutdir={root}",
                f"--basetemp={root / '.pytest-scratch' / 'tests'}",
                ".",
            ],
            plugins=[Results(stream)],
        )


if __name__ == "__main__":
    raise SystemExit(main())
