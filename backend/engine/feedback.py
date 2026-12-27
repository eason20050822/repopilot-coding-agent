"""Extract short traceback evidence. No fixture metadata or file execution here."""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

from .context import production


@dataclass(frozen=True)
class Evidence:
    query: str
    summary: str


def analyze(
    output: str,
    failed: list[str],
    regressions: list[str],
    version: str,
    *,
    files: Collection[str] | None = None,
) -> Evidence:
    names = [f.split("::")[-1].split("[")[0].removeprefix("test_") for f in failed]
    frames = re.findall(r"(?m)^([\w./\\-]+\.py):(\d+):(?: in )?([^\n]*)", output)
    errors = re.findall(r"(?m)^E\s+(.+)", output)
    detail = (errors or [output.strip().split("\n")[-1]])[0].strip()[:240]
    # A stdlib frame may be printed as an absolute path, a relative path with
    # "..", or omitted, depending on pytest, interpreter version and platform.
    # Never let the local install path change a retrieval score.
    source = []
    for raw_path, number, _ in frames:
        path = raw_path.replace("\\", "/").removeprefix("./")
        if path.startswith("/") or ".." in path.split("/"):
            continue
        if production(path) and (files is None or path in files):
            source.append(f"{path}:{number}")
    if version in {"v2", "v3"}:
        # Ignore fresh regressions as possible root causes. The next round runs
        # on the pristine snapshot, so an error created by a bad edit is stale.
        original = [name for f, name in zip(failed, names, strict=True) if f not in regressions]
        useful = list(dict.fromkeys(original))[:5]
        paths = [p for p in source if not p.startswith(("/", ".."))]
        hints = [] if regressions else list(dict.fromkeys(paths))[-3:]
        classes = re.findall(r"(?m)^E\s+([a-zA-Z]+(?:Error|Exception))\b", output)
        reason = list(dict.fromkeys(classes))[:2] if not regressions else []
        # v3 never tokenizes test identifiers for ranking or synthesis.
        query = " ".join([*(useful if version == "v2" else []), *reason, *hints])[:600]
        location = hints[-1] if hints else (useful or ["pytest"])[0]
        if regressions:
            new = regressions[0].split("::")[-1].split("[")[0]
            message = (
                f"已回滚。新增 {len(regressions)} 项回归，含 {new}。重新定位原始失败 {location}。"
            )
        else:
            message = f"已回滚。仍需排查 {location}。{detail}"
        return Evidence(query, message[:400])
    hint = " ".join(names[:3] + source[-2:])
    label = "出现回归" if regressions else "验证未通过"
    location = source[-1] if source else (names or ["pytest"])[0]
    return Evidence(hint, f"{label}，已撤销本轮修改。{location} · {detail}")
