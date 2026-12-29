"""Derive the v4 supplement from immutable local receipts. Never run a generated patch."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from backend.harness_v4.feedback import retry

from .v4_history import analyze, archived
from .v4_lock import OUTPUT
from .v4_verify import audit

NOTES = Path(__file__).with_name("v4_notes.json")
PROTOCOL_COMMIT = "48621abe87d5257bae6060b6015f16810ff261a9"
# Committer timestamp of PROTOCOL_COMMIT, converted from 18:20:35 +08:00.
PROTOCOL_AT = datetime.fromisoformat("2026-12-29T10:20:35+00:00")
REPO = "https://github.com/eason20050822/repopilot-coding-agent"
DASHBOARD = "https://eason20050822.github.io/repopilot-coding-agent/#/eval?study="
TITLE = "v4 行级编辑"
CAUSE = {
    "shape": "格式",
    "syntax": "语法",
    "scope": "越界改动",
    "overlap": "重叠区间",
    "wrapper": "签名冲突",
    "range": "行范围",
    "policy": "静态限制",
    "size": "长度",
    "indent": "缩进",
    "undefined": "未定义名字",
    "import": "导入",
    "snapshot": "原文不符",
    "unchanged": "无变化",
    "review": "审阅拒绝",
    "application": "应用失败",
    "timeout": "超时",
    "regression": "回归",
    "pytest": "仍失败",
}


def lost_indentation(runs: dict) -> list[str]:
    """Post hoc syntax inspection only. No execution, candidate generation or scoring."""
    lost = []
    for key, row in runs.items():
        for n, turn in enumerate(row["turns"], 1):
            proposal = turn["proposal"]
            if proposal["reason"] != "syntax" or "reindent" not in proposal["cleaning"]:
                continue
            try:
                original = json.loads(turn["reply"])["edits"]
            except (json.JSONDecodeError, KeyError, TypeError):
                continue
            # Only compare the same ranges when whitespace is the sole difference.
            before = {(e["start"], e["end"]): e["new_lines"] for e in original}
            edits = proposal["edits"]
            if (
                not edits
                or len(edits) != len(original)
                or any(
                    [s.lstrip(" ") for s in before[(e["start"], e["end"])]]
                    != [s.lstrip(" ") for s in e["new_lines"]]
                    for e in edits
                )
            ):
                continue
            files = {p: code.splitlines() for p, code in row["files"].items()}
            for e in reversed(edits):
                start = e["line"] - 1
                files[e["path"]][start : start + len(e["old_lines"])] = before[
                    (e["start"], e["end"])
                ]
            try:
                for lines in files.values():
                    compile("\n".join(lines) + "\n", "<recorded lines>", "exec", dont_inherit=True)
            except (SyntaxError, ValueError):
                continue
            lost.append(f"{key}/{n}")
    return lost


def effects(checks: dict) -> dict:
    """Post-hoc project-level accounting, without treating partial fixes as wins."""
    changed, preserved, traded = [], [], []
    for key, (baseline, *tests) in checks.items():
        good, bad = set(baseline["passed"]), set(baseline["failed"])
        for test in tests:
            if test is None or test["timed_out"] or test["returncode"] not in (0, 1):
                continue
            observed = set(test["passed"])
            if (
                observed | set(test["failed"]) != good | bad
                or test["skipped"] != baseline["skipped"]
            ):
                continue
            if observed & bad:
                changed.append(key)
                (preserved if good <= observed else traded).append(key)
    return {
        "improved": sorted(set(changed)),
        "preserved": sorted(set(preserved)),
        "trade_only": sorted(set(traded) - set(preserved)),
    }


def compare_effects(runs: dict) -> dict:
    comparisons = {}
    for source in ("loopback", "structured"):
        for name, arm in archived(source)["arms"].items():
            if set(arm["runs"]) != set(runs):
                raise ValueError("Unpaired model projects")
            comparisons[name] = effects({k: r["checks"] for k, r in arm["runs"].items()})
    comparisons["v4"] = effects(
        {k: [r["baseline"], *(t["test"] for t in r["turns"])] for k, r in runs.items()}
    )
    return comparisons


def rounds(cohort: dict) -> list[str]:
    """Display real rather than nominal retry exposure, including rejected proposals."""
    lines = [
        "|轮次|回答|预检拒绝|编译通过|重复补丁|修复过原失败项|发生回归|原测试全过|",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for index in range(3):
        batch = [
            r["attempts"][index] for r in cohort["runs"].values() if len(r["attempts"]) > index
        ]
        lines.append(
            f"|{index + 1}|{len(batch)}|{sum(not a['ready'] for a in batch)}|"
            f"{sum(a['compiled'] for a in batch)}|{sum(a['duplicate'] for a in batch)}|"
            f"{sum(bool(a['fixed']) for a in batch)}|{sum(bool(a['regressions']) for a in batch)}|"
            f"{sum(a['state'] == 'passed' for a in batch)}|"
        )
    return lines


def first_request(study: dict) -> str:
    """Verify the serialized requests. finished_at includes review and pytest."""
    published = datetime.fromisoformat(study["published_at"])
    previous = PROTOCOL_AT
    first = None
    for group in ("projects", "quixbugs"):
        runs = study["cohorts"][group]["runs"].values()
        for i in range(3):
            wave = [r["turns"][i] for r in runs if len(r["turns"]) > i]
            finished = previous
            for turn in sorted(wave, key=lambda t: datetime.fromisoformat(t["started_at"])):
                start = datetime.fromisoformat(turn["started_at"])
                end = start + timedelta(milliseconds=turn["inference_ms"])
                evaluated = datetime.fromisoformat(turn["finished_at"])
                if not previous <= start < end <= evaluated <= published:
                    raise ValueError("Request overlaps another call or falls outside its wave")
                if turn["response"]["system_fingerprint"] != "b13731-3c13a6e30":
                    raise ValueError("Unexpected inference binary")
                previous = end
                finished = max(finished, evaluated)
                first = first or start
            # All decisions from this wave must precede the next wave's prompts.
            previous = finished
    if first is None or first <= PROTOCOL_AT:
        raise ValueError("Missing post-registration request")
    return first.isoformat(timespec="milliseconds")


def supplement() -> dict:
    notes = json.loads(NOTES.read_bytes())
    content = OUTPUT.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if digest != notes["archive_sha256"]:
        raise ValueError("The published v4 receipt bytes changed")
    study = json.loads(content)
    identity = study["identity"]
    if identity["protocol_commit"] != PROTOCOL_COMMIT:
        raise ValueError("Different v4 registration commit")
    result = audit(study)
    for group, cohort in result.items():
        raw = study["cohorts"][group]
        rows = cohort["runs"]
        if list(notes[group]) != list(rows):
            raise ValueError("Review notes must cover the entire run in order")
        for name, row in rows.items():
            note = notes[group][name]
            if not isinstance(note, str) or not note.strip() or "|" in note or "\n" in note:
                raise ValueError("Expected a single review for every program")
            entry = raw["runs"][name]
            row["note"] = note
            for attempt, turn in zip(row["attempts"], entry["turns"], strict=True):
                if attempt["reason"] and attempt["reason"] not in CAUSE:
                    raise ValueError("Unexplained attempt")
                if group == "projects":
                    attempt["diff"] = turn["proposal"]["diff"]
                    attempt["answer"] = turn["reply"]
                    attempt["feedback"] = "" if turn["passed"] else retry(turn)
                attempt["usage"] = {
                    k: attempt["usage"][k] for k in ("prompt_tokens", "completion_tokens")
                }
            if extra := entry["extra"]:
                if group == "projects":
                    row["additional"] = len(extra["additional"])
                    row["failed_after"] = len(extra["failed_after"])
                else:
                    row["additional"] = 1
                    row["failed_after"] = int(not extra["passed_after"])
        cohort["python"] = raw["python"]
    history = analyze()
    return {
        **{
            k: identity[k]
            for k in (
                "solver_sha256",
                "blind_sha256",
                "quix_commit",
                "weights_sha256",
                "harness_sha256",
                "protocol_commit",
            )
        },
        "archive_sha256": digest,
        "protocol_at": PROTOCOL_AT.isoformat(),
        "first_request_at": first_request(study),
        "published_at": study["published_at"],
        "history": {
            k: history[k]
            for k in (
                "top_three",
                "feedback",
                "compiled",
                "regression_proposals",
                "repeated_raw_answers",
            )
        },
        "effects": compare_effects(study["cohorts"]["projects"]["runs"]),
        "lost_indentation": lost_indentation(study["cohorts"]["projects"]["runs"]),
        "public_lost_indentation": lost_indentation(study["cohorts"]["quixbugs"]["runs"]),
        **result,
    }


def timeline(row: dict) -> str:
    seq = " → ".join(
        "通过" if a["state"] == "passed" else CAUSE[a["reason"]] for a in row["attempts"]
    )
    if row["passed"]:
        seq += "，补验通过" if row["accepted"] else "，补验失败"
    return seq


def blocked(cohort: dict) -> dict:
    return dict(
        Counter(
            a["reason"]
            for row in cohort["runs"].values()
            for a in row["attempts"]
            if not a["applied"]
        ).most_common()
    )


def rate(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.1f}%)" if d else "无可验收补丁"


def outcomes(cohort: dict) -> str:
    metrics = cohort["metrics"]
    if not metrics["solved"]:
        return "没有通过原测试的补丁，未触发独立补验。"
    rows = cohort["runs"]
    early = metrics["first"]
    second = sum(r["passed"] and len(r["attempts"]) == 2 for r in rows.values())
    last = metrics["solved"] - early - second
    return (
        f"第 1、2、3 轮分别新增 {early}、{second}、{last} 个原测试全过项目。"
        f"全部胜出补丁共运行 {sum(r.get('additional', 0) for r in rows.values())} 项追加检查，"
        f"失败 {sum(r.get('failed_after', 0) for r in rows.values())} 项。"
    )
