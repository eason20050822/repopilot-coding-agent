"""Extract short traceback evidence. No fixture metadata or file execution here."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .context import production


@dataclass(frozen=True)
class Evidence:
    query: str
    summary: str


def analyze(output: str, failed: list[str], regressions: list[str], version: str) -> Evidence:
    names = [f.split("::")[-1].split("[")[0].removeprefix("test_") for f in failed]
    frames = re.findall(r"(?m)^([\w./\\-]+\.py):(\d+):(?: in )?([^\n]*)", output)
    errors = re.findall(r"(?m)^E\s+(.+)", output)
    detail = (errors or [output.strip().split("\n")[-1]])[0].strip()[:240]
    source = [f"{p}:{n}" for p, n, _ in frames if production(p)]
    hint = " ".join(names[:3] + source[-2:])
    label = "出现回归" if regressions else "验证未通过"
    location = source[-1] if source else (names or ["pytest"])[0]
    return Evidence(hint, f"{label}，已撤销本轮修改。{location} · {detail}")
