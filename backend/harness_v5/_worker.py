"""Trusted pytest entry point for v5. Invoked by sandbox.py, not by project code."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# -I removes both the current directory and the script directory.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from backend.harness_v5.trace import ExecutionTraceDelta
    from backend.sandbox._worker import Results, install_guard
finally:
    if __name__ == "__main__":
        sys.path.pop(0)


class OrderedProbe:
    def __init__(self, plan):
        self.old = frozenset(plan["old"])
        self.order = [*plan["old"], *plan["broken"]]
        self.observed = []
        self.stop = ""

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, session, config, items):
        by_name = {x.nodeid: x for x in items}
        if len(by_name) != len(items) or any(k not in by_name for k in self.order):
            raise pytest.UsageError("Missing or duplicate probe test")
        selected = set(self.order)
        config.hook.pytest_deselected(items=[x for x in items if x.nodeid not in selected])
        items[:] = [by_name[k] for k in self.order]
        self.session = session

    def pytest_collection_finish(self, session):
        if [x.nodeid for x in session.items] != self.order:
            raise pytest.UsageError("Probe selection or order changed")

    def pytest_runtest_logstart(self, nodeid):
        self.observed.append(nodeid)

    def pytest_runtest_logreport(self, report):
        if report.nodeid in self.old and (report.failed or report.skipped):
            self.stop = report.nodeid
            self.session.shouldfail = "Stop after loss of a previously passing test"


def main():
    root = Path.cwd().resolve()
    base = root.parent
    job = json.loads((base / "job.json").read_bytes())
    tracing = job["mode"] == "trace"
    plugin = (
        ExecutionTraceDelta(root, job["functions"], job["budget"]) if tracing else OrderedProbe(job)
    )
    with (
        (base / "nodes.jsonl").open("x", encoding="utf8") as nodes,
        (base / "observation.json").open("x", encoding="utf8") as output,
    ):
        install_guard(root)
        sys.path.insert(0, str(root))
        if (root / "src").is_dir():
            sys.path.insert(1, str(root / "src"))
        status = pytest.main(
            [
                "-vv",
                "--tb=short",
                "--no-header",
                "--color=no",
                "-p",
                "no:cacheprovider",
                "-c",
                str(base / "pytest.ini"),
                f"--rootdir={root}",
                f"--confcutdir={root}",
                f"--basetemp={root / '.pytest-scratch' / 'tests'}",
                ".",
            ],
            plugins=[Results(nodes), plugin],
        )
        observed = plugin.records if tracing else {"order": plugin.observed, "stop": plugin.stop}
        json.dump(observed, output, ensure_ascii=True, allow_nan=False)
        return int(status)


if __name__ == "__main__":
    raise SystemExit(main())
