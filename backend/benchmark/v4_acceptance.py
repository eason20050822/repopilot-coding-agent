"""Post-inference scoring only. Never pass this source or its results to the model."""

from __future__ import annotations

import ast
import tempfile
from pathlib import Path

from backend.harness_v4.edits import sha
from backend.harness_v4.execution import SECONDS
from backend.sandbox import Workspace
from backend.sandbox.patch import apply_diff

from . import transfer, transfer_acceptance, v3_acceptance
from .run_swe_eval import write

ADDED = Path(__file__).with_name("v4_properties.py")


def extra_source(name: str) -> str:
    if not name.isidentifier():
        raise ValueError("Invalid function name")
    text = ADDED.read_text(encoding="utf-8").rstrip()
    names = {fn.name for fn in ast.parse(text).body if isinstance(fn, ast.FunctionDef)}
    if "check_" + name not in names:
        return transfer_acceptance.extra_source(name)
    return (
        text
        + "\n\n\ndef test_independent_property():\n"
        + f"    from python_programs.{name} import {name} as observed\n"
        + f"    check_{name}(observed)\n"
    )


def property_check(source: Path, name: str, baseline: dict, patch: str | None) -> dict:
    code = extra_source(name)
    with tempfile.TemporaryDirectory(prefix="rp-v4-extra-") as tmp:
        root = Path(tmp).resolve()
        transfer.setup(source, root, name)
        write(root / transfer_acceptance.EXTRA, code)
        with Workspace(root) as ws:
            before = transfer_acceptance.verify_result(
                ws.run_pytest(timeout=SECONDS), baseline, False
            )
            if before:
                raise RuntimeError(f"Supplementary property does not expose the original: {name}")
            if patch is None:
                return {"extra_sha256": sha(code), "passed_before": before}
            apply_diff(ws.root, patch)
            result = ws.run_pytest(timeout=SECONDS)
            after = transfer_acceptance.verify_result(result, baseline, True)
            return {
                "diff_sha256": sha(patch),
                "extra_sha256": sha(code),
                "passed_before": before,
                "passed_after": after,
                "line_limit_after": "RuntimeError: production line limit" in result.output,
            }


def accept(group: str, name: str, source: Path, row: dict) -> dict | None:
    last = row["turns"][-1]
    if not last["passed"]:
        return None
    diff = last["proposal"]["diff"]
    if group == "projects":
        return v3_acceptance.verify((name, diff))
    return property_check(source, name, row["baseline"], diff)
