"""Launch a fixed pytest entrypoint, stream bounded logs and reap on timeout."""

from __future__ import annotations

import codecs
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .collection import collection_settings

_LOG_LIMIT = 64 * 1024
Spectrum = dict[str, dict[int, tuple[int, int]]]


@dataclass
class TestResult:
    returncode: int
    output: str
    timed_out: bool = False
    passed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    duration_ms: int = 0
    spectrum: Spectrum = field(default_factory=dict)

    def as_dict(self) -> dict:
        payload = asdict(self)
        if not self.spectrum:
            payload.pop("spectrum")
        return payload


def _environment(scratch: Path) -> dict[str, str]:
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "SYSTEMDRIVE") if k in os.environ}
    for key in ("TMPDIR", "TEMP", "TMP", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
        env[key] = str(scratch)
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    return env


def _kill_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        # Python virtualenv launchers on Windows may own a second python.exe.
        taskkill = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
        with suppress(OSError, subprocess.TimeoutExpired):
            subprocess.run(
                [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
                check=False,
                timeout=4,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
    else:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    if process.poll() is None:
        process.kill()
    process.wait()


class _Log:
    def __init__(self, callback: Callable[[str], None] | None):
        self.callback = callback
        self.lines: deque[str] = deque()
        self.size = 0
        self.truncated = False

    def append(self, line: str) -> None:
        self.lines.append(line)
        self.size += len(line.encode("utf-8"))
        while self.size > _LOG_LIMIT:
            self.truncated = True
            self.size -= len(self.lines.popleft().encode("utf-8"))
        if self.callback is not None and not self.truncated:
            try:
                self.callback(line.rstrip("\r\n"))
            except Exception:
                # Disconnects must not stop us draining the subprocess pipe.
                self.callback = None

    def render(self) -> str:
        prefix = "[earlier pytest output truncated]\n" if self.truncated else ""
        return prefix + "".join(self.lines).replace("\r\n", "\n")


def _outcomes(report: Path) -> dict[str, str]:
    """Use structured pytest reports. A teardown failure overrides a passed call."""
    results: dict[str, str] = {}
    if report.is_file():
        with report.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.endswith("\n"):  # killed mid-write
                    break
                node, status = json.loads(line)
                if results.get(node) != "failed":
                    results[node] = status
    return results


def _read_spectrum(path: Path, permitted: tuple[str, ...]) -> Spectrum:
    if not permitted or not path.is_file() or path.stat().st_size > 8_000_000:
        return {}
    try:
        allowed = set(permitted)
        return {
            key: {int(row): (int(f), int(p)) for row, (f, p) in hits.items()}
            for key, hits in json.loads(path.read_bytes()).items()
            if key in allowed
        }
    except (ValueError, AttributeError, TypeError, OverflowError, RecursionError):
        return {}


def run_in_copy(
    root: Path,
    timeout: float,
    on_line: Callable[[str], None] | None,
    *,
    trace_files: tuple[str, ...] = (),
) -> TestResult:
    """Run pytest in a disposable copy. The optional line sink must return.

    The subprocess deadline is enforced independently of the sink. Once the
    process is reaped, deliver the bounded output before publishing the result.
    """
    scratch = root / ".pytest-scratch"
    scratch.mkdir(exist_ok=True)
    report = root.parent / "nodes.jsonl"
    if trace_files:
        (root.parent / "trace.json").write_text(json.dumps(trace_files), encoding="utf-8")
    # Rebuild just the three validated naming rules. Never load a project's
    # addopts, testpaths, pythonpath or plugin configuration into the worker.
    try:
        rules = collection_settings(root)
    except ValueError as exc:
        return TestResult(4, f"[sandbox] {exc}\n")
    config = "[pytest]\n" + "".join(f"{k} = {' '.join(v)}\n" for k, v in rules.items())
    (root.parent / "pytest.ini").write_text(config, encoding="utf-8")
    worker = Path(__file__).with_name("_worker.py").resolve()
    command = [sys.executable, "-I", "-B", "-u", "-X", "utf8", str(worker)]
    start = time.monotonic()
    log = _Log(on_line)
    timed_out = False
    with subprocess.Popen(
        command,
        cwd=root,
        env=_environment(scratch),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=os.name != "nt",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as process:

        def drain() -> None:
            assert process.stdout is not None
            # readline(size) bounds allocation for arbitrarily long lines, but
            # its chunk boundary need not coincide with a Unicode code point.
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            while raw := process.stdout.readline(4096):
                log.append(decoder.decode(raw))
            if tail := decoder.decode(b"", final=True):
                log.append(tail)

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(process)
        except BaseException:
            _kill_tree(process)
            raise
        finally:
            # Popen.__exit__ closes stdout. A timed join can close it while
            # the reader is still inside a callback, lose the tail and emit
            # stale log events into the next repair round.
            reader.join()
        if timed_out:
            log.append(f"\n[sandbox] pytest timeout after {timeout:g}s, process tree terminated\n")
    outcomes = _outcomes(report)
    return TestResult(
        returncode=124 if timed_out else process.returncode,
        output=log.render(),
        timed_out=timed_out,
        passed=[node for node, status in outcomes.items() if status == "passed"],
        failed=[node for node, status in outcomes.items() if status == "failed"],
        skipped=[node for node, status in outcomes.items() if status == "skipped"],
        duration_ms=round((time.monotonic() - start) * 1000),
        spectrum=_read_spectrum(root.parent / "spectrum.json", trace_files),
    )
