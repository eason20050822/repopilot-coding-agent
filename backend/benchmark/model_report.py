"""Validate supplementary local inference traces offline. Never execute archived code."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import httpx

from backend.config import PROJECT, Settings
from backend.engine.context import Context, Slice, production
from backend.engine.remote import complete
from backend.graph.types import Event, Report
from scripts import function_adapter as adapter
from scripts import structured_bridge

from .catalog import available
from .freeze import HERE, manifest, verify_suite
from .generalization import SPLITS
from .loopback_study import ARTIFACTS, MODES, QWEN, WEIGHTS, summarize
from .recording import validate_pytest
from .run_swe_eval import _clean, write
from .structured_study import CODE, METHOD
from .verify_patches import digest

ARCHIVE = HERE / "experiments/loopback.json"
DOC = PROJECT / "docs/LOCAL_MODEL_RESULTS.md"
BODY_ARCHIVE = HERE / "experiments/structured.json"
TITLES = {"native": "直接生成 Diff", "function": "单函数转换", METHOD: "结构化函数体"}


def inspect_context(body: str, names: list[str], source: Path) -> Context:
    """Bind every snippet to the claimed lines of the registered production source."""
    snippets = []
    markers = adapter.sources(body)
    for src, label in zip(markers, names, strict=True):
        path, _, name = label.partition(":")
        if (
            path != src.path
            or not production(path)
            or Path(path).name != path
            or "/" in path
            or "\\" in path
        ):
            raise RuntimeError("Unexpected source in prompt")
        lines = (source / path).read_text(encoding="utf-8").splitlines(keepends=True)
        end = src.start - 1 + len(src.text.splitlines())
        if not src.text or "".join(lines[src.start - 1 : end]) != src.text:
            raise RuntimeError("Prompt is not an excerpt of the registered original")
        snippets.append(Slice(path, src.start, name, src.text))
    repo_map = body.split("# " + markers[0].path + ":", 1)[0].removesuffix("\n")
    return Context(tuple(snippets), 0, repo_map)


def reconstruct(mode: str, call: dict, issue: str, ctx: Context, previous: str):
    """Repeat prompt construction and response parsing with an in-memory transport."""

    def reply(request):
        original = json.loads(request.content)
        raw = call["response"]
        if mode == METHOD:
            if _clean(original) != call["original"]:
                raise RuntimeError("Unexpected original body request")
            payload = structured_bridge.prepare(original)
            patch, conversion = structured_bridge.propose(original, raw)
        elif mode == "function":
            payload = adapter.request(original)
            patch, conversion = adapter.propose(original["messages"], raw)
        elif mode == "native":
            payload = original
            patch, conversion = (raw, "native") if raw.strip() else (adapter.INVALID, "empty")
        else:
            raise RuntimeError("Unknown bridge")
        if _clean(payload) != call["input"] or conversion != call["conversion"]:
            raise RuntimeError("Prompt, response type or generation parameters changed")
        return httpx.Response(200, json={"choices": [{"message": {"content": patch}}]})

    return complete(
        Settings(base_url="http://127.0.0.1:1/v1", api_key="offline", model=QWEN),
        ctx,
        issue,
        previous,
        transport=httpx.MockTransport(reply),
    )


def verify_trial(mode: str, row: dict, source: Path, issue: str) -> list[dict]:
    r = Report.model_validate(row["report"])
    checks = [
        Event(
            seq=n,
            node="APPLY_AND_VERIFY" if check["attempt"] else "REPRODUCE_BUG",
            kind="result",
            attempt=check["attempt"],
            message="",
            elapsed_ms=0,
            data=check,
        )
        for n, check in enumerate(row["checks"], 1)
    ]
    validate_pytest(r, checks)
    if len(r.attempts) != 3 and r.status == "failed":
        raise RuntimeError("Incomplete model trial")
    previous = ""
    results = []
    for n, (a, call, review, labels) in enumerate(
        zip(r.attempts, row["calls"], row["review"], row["retrievals"], strict=True), 1
    ):
        payload = call.get("original", call["input"])["messages"][1]["content"]
        ctx = inspect_context(json.loads(payload)["context"], labels, source)
        proposal = reconstruct(mode, call, issue, ctx, previous)
        previous = a.reflection + "\n" + a.diff
        if (
            (a.diff, a.rule, a.target) != (proposal.diff, proposal.rule, proposal.target)
            or n != a.number
            or review["sha256"] != digest(a.diff)
            or review["status"] not in {"approve", "not_applicable"}
            or a.applied != (review["status"] == "approve")
            or a.rolled_back != (a.applied and not a.passed)
            or call["inference_ms"] <= 0
            or not 0 <= call["usage"]["completion_tokens"] <= 2048
            or call["usage"]["prompt_tokens"] <= 0
        ):
            raise RuntimeError("Invalid response, approval, usage or rollback")
        if a.syntax_ok:
            check = next(c for c in row["checks"] if c["attempt"] == n)
            passed = (
                check["returncode"] == 0
                and not check["failed"]
                and not check["skipped"]
                and set(check["passed"]) == set(r.baseline_passed + r.baseline_failed)
            )
            if a.passed != passed:
                raise RuntimeError("Model outcome disagrees with tests")
        if a.passed != (n == len(r.attempts) and r.status == "passed" and r.diff == a.diff):
            raise RuntimeError("Invalid final model decision")
        if not a.applied:
            reason = a.detail.removeprefix("PatchError: ").split(" near line ")[0]
            if mode == METHOD:
                reason = call["conversion"] if call["conversion"] != "converted" else reason
            elif call["conversion"] == "invalid":
                try:
                    adapter.convert(call["response"], ctx.text)
                except (ValueError, SyntaxError, TypeError, OverflowError, RecursionError) as exc:
                    reason = "Invalid Python" if isinstance(exc, SyntaxError) else str(exc)[:90]
            state = "blocked"
        elif a.passed:
            state, reason = "passed", ""
        else:
            state = "rolled_back"
            reason = (
                "timeout"
                if a.detail == "pytest timeout"
                else "pytest"
                if a.syntax_ok
                else "compile"
            )
        results.append(
            {
                "state": state,
                "reason": reason,
                "regressions": len(a.regressions),
                "hash": review["sha256"],
                "diff": a.diff if a.applied else "",
            }
        )
    return results


def analyze(archive: dict | None = None, *, body: bool = False, starts: dict | None = None) -> dict:
    """Cross-check the registered study, recompute the two arms and compact them for the UI."""
    raw = archive if archive is not None else json.loads(ARCHIVE.read_bytes())
    identity = {
        **verify_suite(),
        "model": QWEN,
        "weights_sha256": WEIGHTS,
        "study_sha256": manifest(CODE if body else ARTIFACTS)["sha256"],
    }
    modes = (METHOD,) if body else MODES
    if raw["study"] != identity or set(raw["arms"]) != set(modes):
        raise RuntimeError("Mismatched model, study code, solver or corpus")
    cases = available()
    result = {**identity, "at": raw["at"], "arms": {}}
    if starts is None:
        starts = {}
    for mode in modes:
        arm = raw["arms"][mode]
        metrics = summarize(arm["runs"])
        if metrics != arm["metrics"]:
            raise RuntimeError("Model aggregates disagree with original attempts")
        surviving = set()
        errors = Counter()
        cases_for_view = {}
        redactions = []
        repeated = 0
        verified = 0
        for i in SPLITS["blind"]:
            case, path = cases[i]
            row = arm["runs"][i]
            if row["case"] != i or row["mode"] != mode or row["study"] != identity:
                raise RuntimeError("Unexpected model record identity")
            initial = row["calls"][0]
            evidence = initial.get("original", initial["input"])["messages"][1]
            if starts.setdefault(i, evidence) != evidence:
                raise RuntimeError("Different evidence in first user message")
            for n, call in enumerate(row["calls"], 1):
                if "<local>" in call["input"]["messages"][1]["content"]:
                    redactions.append(f"{i}/{n}")
            steps = verify_trial(mode, row, path, case.issue)
            repeated += len(steps) - len({s["hash"] for s in steps})
            errors.update(s["reason"] for s in steps if s["state"] == "blocked")
            passed = row["report"]["status"] == "passed"
            accepted = None
            if passed:
                surviving.add(i)
                details = arm["acceptance"][i]
                extra = (HERE / "acceptance" / f"test_{i}.py").read_text(encoding="utf-8")
                if (
                    details["case_id"] != i
                    or details["diff_sha256"] != digest(row["report"]["diff"])
                    or details["extra_sha256"] != digest(extra)
                    or not details["additional"]
                    or not set(details["failed_after"]) <= set(details["additional"])
                    or not set(details["failed_before"]) <= set(details["additional"])
                    or details["original_count"]
                    != len(row["report"]["baseline_passed"] + row["report"]["baseline_failed"])
                ):
                    raise RuntimeError("Unmatched supplementary evidence")
                accepted = not details["failed_after"]
                verified += accepted
            cases_for_view[i] = {"attempts": steps, "passed": passed, "accepted": accepted}
        if (
            set(arm["acceptance"]) != surviving
            or sum(errors.values()) + metrics["applied"] != metrics["proposed"]
        ):
            raise RuntimeError("Invalid accounting for tests or review")
        result["arms"][mode] = {
            "title": TITLES[mode],
            "metrics": metrics,
            "runs": cases_for_view,
            "blocked": dict(errors.most_common()),
            "repeated": repeated,
            "redactions": redactions,
            "verified": verified,
            "projects_applied": sum(
                any(s["state"] != "blocked" for s in row["attempts"])
                for row in cases_for_view.values()
            ),
            "pytest": sum(len(row["checks"]) for row in arm["runs"].values()),
        }
    return result


def model_data() -> dict:
    starts = {}
    original = analyze(starts=starts)
    followup = analyze(json.loads(BODY_ARCHIVE.read_bytes()), body=True, starts=starts)
    original["arms"].update(followup["arms"])
    original["body_sha256"] = followup["study_sha256"]
    original["body_at"] = followup["at"]
    return original


def document(data: dict) -> str:
    arms = data["arms"]
    lines = [
        "# 本机代码模型实测",
        "",
        "**用途**　分开测量模型生成、格式转换与测试验收。这里使用已经得知主评测结果的 30 个项目，"
        "属于后续实验。主成绩仍为[冻结后的确定性 v3](V3_REPORT.md) 3/30。不同方法的成功题不合并计分。",
        "",
        "使用同一份 [Qwen2.5-Coder 7B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF)"
        " 在本机通过兼容端点实际推理。首次用户证据逐题相同。每次最多生成 2,048 个 token，每题最多三次回答。"
        "每个不合格式的回答也占一次。没有用模型模拟响应代替推理。下文的离线检查才使用已存的响应。",
        "",
        "- [先冻结的两组](LOOPBACK_PROTOCOL.md)分别请求原始补丁和仅一个完整函数。第二组比对 AST 签名后才允许转成 Diff。",
        "- [后续单独冻结的第三组](STRUCTURED_PROTOCOL.md)在已知前两组结果后增加。它还改变了输入排版，"
        "用 JSON Schema 约束模型选择片段并返回函数体逐行内容。程序恢复签名及缩进。"
        "重试时收到的反馈与检索结果可能分化，差异不能只归因于解码约束。",
        "",
        "## 逐级核对",
        "",
        "|方式|模型回答|未应用|应用|通过编译|回滚|超时|pytest 次数含基线|进入测试的项目|首轮通过|三轮内通过|曾回归|补充验收通过|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for arm in arms.values():
        m = arm["metrics"]
        audit = f"{arm['verified']}/{m['solved']}" if m["solved"] else "无成功补丁"
        lines.append(
            f"|{arm['title']}|{m['proposed']}|{m['proposed'] - m['applied']}|{m['applied']}|"
            f"{m['compiled']}|{m['rollbacks']}|{m['timeouts']}|{arm['pytest']}|"
            f"{arm['projects_applied']}/30|{m['solved_first']}/30|{m['solved']}/30|{m['regressions']}/30|{audit}|"
        )
    lines += [
        "",
        "全部项目先独立复现原始故障。只有能应用、编译通过的提案才会启动修复后测试。"
        "没有可用补丁时，低回归率的主要原因是较少进入执行阶段。"
        "第一组只有同一项目反复提出的改动能够应用。第二组经常多写一个类、导入或多个函数，因输出不符合约定而被拦截。",
        "",
        "|方式|输入 token|输出 token|累计请求秒数|重复补丁记录|",
        "|---|---:|---:|---:|---:|",
    ]
    for arm in arms.values():
        m = arm["metrics"]
        lines.append(
            f"|{arm['title']}|{m['prompt_tokens']:,}|{m['completion_tokens']:,}|"
            f"{m['inference_ms'] / 1000:.3f}|{arm['repeated']}|"
        )
    lines += [
        "",
        "token 直接取自推理服务。请求时间按调用累加，含排队，两个项目可同时提交，因此不能视为总墙钟时间。"
        "重复指同一题内提案摘要相同，包含转换失败后得到的统一不可用标志，不能据此推算模型回复重复率。",
        "",
        "## 未应用的原因",
        "",
    ]
    for arm in arms.values():
        counts = "，".join(f"`{reason}` {count} 次" for reason, count in arm["blocked"].items())
        lines.append(f"- {arm['title']}共 {sum(arm['blocked'].values())} 次。{counts}。")
    lines += [
        "",
        "补丁块不完整表示声明的行数与实际内容不一致，不等于达到模型生成长度上限。"
        "结构化组的 invalid 包括额外函数包装、索引无效、非单行元素或签名不匹配，"
        "unchanged 表示可执行语法树不变，syntax 表示未通过转换前的语法检查。"
        "未应用时不会把转换标志当作可下载的成功补丁。",
        "",
        "## 逐题记录",
        "",
        "表格每格从左至右列出实测结果。通过原测试后再注明独立验收。所有可应用提案都先按摘要逐份审阅。",
        "",
        "|项目|" + "|".join(arm["title"] for arm in arms.values()) + "|",
        "|---|---|---|---|",
    ]
    state = {"blocked": "拦截", "passed": "通过", "rolled_back": "回滚"}
    projects = available()
    for i in SPLITS["blind"]:
        values = []
        for arm in arms.values():
            row = arm["runs"][i]
            seq = " → ".join(state[step["state"]] for step in row["attempts"])
            if row["passed"]:
                seq += "，额外通过" if row["accepted"] else "，额外失败"
            values.append(seq)
        lines.append(f"|{i} {projects[i][0].title}|" + "|".join(values) + "|")
    redactions = [f"{mode}/{case}" for mode, arm in arms.items() for case in arm["redactions"]]
    lines += [
        "",
        "## 可审计范围",
        "",
        f"- 模型权重摘要为 `{data['weights_sha256']}`。冻结图与题库摘要见[主报告](V3_REPORT.md)。",
        f"- [先行两组](https://github.com/eason20050822/repopilot-coding-agent/tree/v3-loopback-protocol)代码摘要为 `{data['study_sha256']}`，"
        f"[第三组](https://github.com/eason20050822/repopilot-coding-agent/tree/v3-structured-protocol)为 `{data['body_sha256']}`。",
        "- 归档先做路径与对象地址脱敏。以下重试输入的已转义 Python 源码片段也被路径正则替换为 `<local>/`，"
        "分别是 "
        + "、".join(redactions)
        + "。可从前一轮的反馈与 Diff 重建。脱敏发生在实际推理之后。",
        "- [原始两组](../backend/benchmark/experiments/loopback.json)与[第三组](../backend/benchmark/experiments/structured.json)收录模型输出、输入、用量、"
        "审阅摘要及真实测试项。只读运行 `python -m backend.benchmark.model_report --check` 可以核对源片段、"
        "重建输入和转换结果，并从明细复算总表。该命令不调用模型或执行归档代码。",
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = model_data()
    content = document(data)
    if args.check:
        if DOC.read_text(encoding="utf-8") != content:
            raise RuntimeError("Stale supplementary model report")
    else:
        write(DOC, content)
    for name, arm in data["arms"].items():
        print(name, arm["metrics"]["proposed"], "requests", arm["metrics"]["solved"], "solved")


if __name__ == "__main__":
    main()
