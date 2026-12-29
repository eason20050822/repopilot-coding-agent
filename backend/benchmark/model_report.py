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

from . import v4_results as v4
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


def document(data: dict, harness: dict | None = None) -> str:
    harness = harness or v4.supplement()
    arms = data["arms"]
    if any(data[k] != harness[k] for k in ("solver_sha256", "blind_sha256", "weights_sha256")):
        raise ValueError("Model experiments are not paired")
    cohort = harness["projects"]
    new = cohort["metrics"]
    tested_old = {
        i
        for i, r in arms["body"]["runs"].items()
        if any(s["state"] != "blocked" for s in r["attempts"])
    }
    tested_new = {i for i, r in cohort["runs"].items() if any(s["compiled"] for s in r["attempts"])}
    repeated = sum(
        a["duplicate"] and a["compiled"] for row in cohort["runs"].values() for a in row["attempts"]
    )
    regressions = sum(
        bool(a["regressions"]) for row in cohort["runs"].values() for a in row["attempts"]
    )
    history = harness["history"]
    feedback = [a for row in cohort["runs"].values() for a in row["attempts"][:-1]]
    tested = [a for a in feedback if a["compiled"]]
    causes = history["top_three"]
    fb = history["feedback"]
    trials = []
    for arm in arms.values():
        m = arm["metrics"]
        if m["compiled"] != m["applied"] or arm["pytest"] != m["total"] + m["compiled"]:
            raise RuntimeError("Project-level execution requires an applied and compiled patch")
        trials.append(
            {
                **m,
                "title": arm["title"],
                "first": m["solved_first"],
                "tested": arm["projects_applied"],
                "accepted": arm["verified"],
                "pytest": arm["pytest"],
                "duplicate": arm["repeated"],
            }
        )
    trials.append({**new, "title": v4.TITLE})
    lines = [
        "# 本机 7B 修复实测 · 从模型回答到独立验收",
        "",
        f"[打开四协议漏斗]({v4.DASHBOARD}v4) · [查阅预注册协议](V4_HARNESS_PROTOCOL.md) · [返回文档目录](README.md)",
        "",
        f"**v4 的 {new['proposed']} 次本机回答中，{new['compiled']} 次生成了可应用并编译的补丁。"
        f"{new['tested']}/30 个项目进入测试，{new['solved']}/30 通过原测试，未触发补验。**",
        "",
        "同一份 [Qwen2.5-Coder 7B Instruct Q4_K_M](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF)"
        "，同一批 041–070，每次最多生成 2,048 token，每题最多三轮，首过即停。"
        "这批题在研究协议前已有结果。以下是盲测集上的探索性复测，"
        "[确定性 v3 首次盲测](V3_REPORT.md)仍为 3/30。公开题见[独立迁移报告](TRANSFER_RESULTS.md)。",
        "",
        "## 四种协议的逐级结果",
        "",
        "|输出协议|有效输出 / 回答|编译通过 / 回答|进入测试 / 项目|首轮修通|三轮内修通|原测及补验均过|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for m in trials:
        lines.append(
            f"|{m['title']}|{v4.rate(m['applied'], m['proposed'])}|{v4.rate(m['compiled'], m['proposed'])}|"
            f"{m['tested']}/{m['total']}|{m['first']}/{m['total']}|{m['solved']}/{m['total']}|{m['accepted']}/{m['total']}|"
        )
    lines += [
        "",
        "有效输出指补丁确实应用成功。编译检查发生在应用后。两列按全部实际回答计，包含拦截和重复回答。"
        "进入测试按至少一份补丁执行过 pytest 的项目去重，基线不算。最后三列均保留全部 30 题为分母。"
        "四组都没有通过原测试的补丁，未触发独立补验。最后一列为同时满足两个条件的项目数。",
        "",
        f"**为什么编译次数增加，进入测试的项目数却没变？** 结构化函数体与 v4 仅有 {len(tested_old & tested_new)} 个项目"
        f"都能进入测试。v4 新覆盖 {len(tested_new - tested_old)} 个项目，也失去 {len(tested_old - tested_new)} 个。"
        f"按同题补丁摘要去重，v4 的 {new['compiled']} 次编译中只有 {new['compiled'] - repeated} 份不同补丁，"
        f"按次计算有 {regressions} 次引入回归。能写出合法编辑，仍可能改错位置或破坏旧行为。",
        "",
        "- 仅 v4 进入测试的题目为 " + "、".join(sorted(tested_new - tested_old)) + "。",
        "- 仅函数体协议进入测试的题目为 " + "、".join(sorted(tested_old - tested_new)) + "。",
        "",
        "## 旧协议何处丢失了回答",
        "",
        "直接 Diff 只有同一项目的三份回答可应用。单函数组常多写类、导入或多个定义。"
        "[重跑历史转换器](../backend/benchmark/v4_history.py)后可以把第三组的 64 次未转换定位到具体首个异常。",
        "",
        "|旧标签|首个阻断点|次数|",
        "|---|---|---:|",
        f"|`invalid`|模型在函数体内又写了一层同名定义|{causes['nested_definition']}|",
        f"|`syntax`|字符串字面量未闭合|{causes['unclosed_string']}|",
        f"|`unchanged`|AST 与原来一致|{causes['unchanged_ast']}|",
        "",
        f"所有 `invalid` 都落在第一项。其余两项分属独立标签。{history['compiled']} 次可编译提案中，"
        f"{history['regression_proposals']} 次让原本通过的用例失效。题内逐字相同的重复回答共 {history['repeated_raw_answers']} 次。"
        f"{fb['retries']} 条重试反馈中，{fb['placeholder']} 条含格式失败占位符，{fb['assert_text']} 条含字面串 `assert `，"
        f"仅 {fb['over_900_chars']} 条超过 900 字符。没有证据把失败主要归因于提示过长。",
        "",
        "## v4 改了什么",
        "",
        "- [直接 Diff 与单函数](LOOPBACK_PROTOCOL.md)、[结构化函数体](STRUCTURED_PROTOCOL.md)共享首轮检索证据。"
        "第二组要求唯一函数并保留签名，第三组用 JSON Schema 请求片段编号和函数体。",
        "- [v4 预注册](V4_HARNESS_PROTOCOL.md)改用带全局行号的小仓生产代码和精简失败断言。一次替换一至两段原文。"
        "清洗围栏、误带的同签名函数头与缩进，编译并检查导入后按补丁 SHA‑256 逐份审阅。"
        "每次回答均占用一轮。失败回滚后优先反馈新回归和观测值。",
        f"- 这次 {new['decoded']} 条回答解码成功，{new['ready']} 条通过预检，其中 {new['pairs']} 条改两段。"
        f"除标准缩进对齐外，{new['cleaned']} 条触发其他清洗。预检、上下文、提示和解码同时变化，"
        "无法从这一轮对照中量出任一组件的独立收益。",
        "",
        *v4.rounds(cohort),
        "",
        f"上表各列按本轮回答计，原失败项转绿与发生回归可以同时出现。"
        f"实际 {len(feedback)} 次重试中，{len(tested)} 次有上轮 pytest 观测可用，"
        f"其中 {sum('assert ' in a['feedback'] for a in tested)} 条上轮反馈含字面串 `assert `。"
        "其余重试只能引用原始基线与上次未能执行的原因。重复补丁照常验证并占用一轮。",
        "",
        "### 清洗器自身的误伤",
        "",
        "对被判为语法失败且只改变了行首空格的提案，事后把原答逐行放回它指定的同一区间，"
        "仅在内存里检查语法。以下回答在原缩进下能编译，经过对齐之后反而不能编译。"
        "编号按项目与轮次列出。未对原缩进版本跑测试，不能推断会修好几题，也不改分。",
        "",
        "、".join(harness["lost_indentation"]) or "未发现此类回答。",
        "",
        f"例如 [064 第一轮]({v4.DASHBOARD}v4&case=064)，模型把条件与异常拆成相邻的两个单行编辑。"
        "原答的缩进依次为 8、12 格。两处旧语句原本同级，适配器逐段重新对齐至 8、8 格，"
        "让条件失去子句。预检只对同一段内的两行块尝试缩进修复，覆盖不到这种跨段依赖。",
        "",
        "## 哪些改动只解决了部分问题",
        "",
        "以下是事后诊断，整题成绩保持不变。只看完整执行、未超时且活动用例与跳过列表不变的测试。"
        "同一题可有多次尝试。只要一份补丁让原失败项转绿且保住全部原通过项，就归入第三列，"
        "即使另一份补丁曾经引起回归。下表按项目去重，不拼接不同轮次的改动。",
        "",
        "|协议|至少一条原失败转绿|其中曾保住全部原通过项|改善只伴随回归|",
        "|---|---:|---:|---:|",
    ]
    for key, item in harness["effects"].items():
        title = v4.TITLE if key == "v4" else arms[key]["title"]
        lines.append(
            f"|{title}|{len(item['improved'])}/30|{len(item['preserved'])}/30|{len(item['trade_only'])}/30|"
        )
    kept = harness["effects"]["v4"]["preserved"]
    lines += [
        "",
        "v4 有局部改善且保住原通过项的项目为 "
        + ("、".join(kept) or "无")
        + "。这项统计包含整题成功。",
        "",
        f"在 [051 的分页]({v4.DASHBOARD}v4&case=051) 和 [061 的排版]({v4.DASHBOARD}v4&case=061) 中，"
        "模型三次都修好了两条原始失败断言，同时分别破坏一条和三条旧测试。"
        "如果只重跑最初失败的用例，这两个项目就会被误判为已修复。"
        f"[060 的偏好更新]({v4.DASHBOARD}v4&case=060) 则保住原通过项，但只解决了关闭邮件这一个需求。",
        "",
        "## 成本与失败去向",
        "",
        "|协议|未应用|回滚|超时|曾回归的项目|pytest 含基线|输入 token|输出 token|累计请求秒数|重复记录|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in trials:
        lines.append(
            f"|{m['title']}|{m['proposed'] - m['applied']}|{m['rollbacks']}|{m['timeouts']}|"
            f"{m['regressions']}/{m['total']}|{m['pytest']}|{m['prompt_tokens']:,}|"
            f"{m['completion_tokens']:,}|{m['inference_ms'] / 1000:.3f}|{m['duplicate']}|"
        )
    lines += [
        "",
        "用量来自推理服务，秒数为各请求耗时之和，含排队。前三组可并发，v4 单并发。"
        "pytest 次数不含补验。前三组重复记录包括统一失败占位符，v4 仅计同题非空补丁摘要重复。"
        "少量回归也可能源于很少进入测试。下列为未应用原因。",
        "",
    ]
    for title, counts in [(a["title"], a["blocked"]) for a in arms.values()] + [
        (v4.TITLE, v4.blocked(cohort))
    ]:
        detail = "，".join(f"`{reason}` {n} 次" for reason, n in counts.items())
        lines.append(f"- {title}共 {sum(counts.values())} 次。{detail or '无拦截'}。")
    lines += [
        "",
        "补丁块不完整表示声明行数与实际内容不符，无法据此判断生成是否达到长度上限。",
        "",
        "## 逐题复盘",
        "",
        "按实际轮次由左到右排列。v4 的“回归”表示原通过项丢失，“仍失败”表示仍有原始故障，两者都已回滚。"
        "其他阻断原因发生在测试前。点击项目名可查逐轮补丁，末列为本轮之后写下的复盘。"
        "原确定性引擎的记录见[逐题案例](V3_CASEBOOK.md)。",
        "",
        "|项目|" + "|".join(arm["title"] for arm in arms.values()) + "|v4 实际轮次|v4 复盘|",
        "|---|---|---|---|---|---|",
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
        h = cohort["runs"][i]
        lines.append(
            f"|[{i} {projects[i][0].title}]({v4.DASHBOARD}v4&case={i})|"
            + "|".join(values)
            + f"|{v4.timeline(h)}|{h['note']}|"
        )
    redactions = [f"{mode}/{case}" for mode, arm in arms.items() for case in arm["redactions"]]
    lines += [
        "",
        "## 可审计范围",
        "",
        f"- 模型权重摘要为 `{data['weights_sha256']}`。冻结图与题库摘要见[主报告](V3_REPORT.md)。",
        f"- [先行两组]({v4.REPO}/tree/v3-loopback-protocol)代码摘要为 `{data['study_sha256']}`，"
        f"[第三组]({v4.REPO}/tree/v3-structured-protocol)为 `{data['body_sha256']}`。",
        "- 旧档先做路径与对象地址脱敏。以下重试输入的已转义 Python 源码片段也被路径正则替换为 `<local>/`，"
        "分别是 "
        + "、".join(redactions)
        + "。可从前一轮的反馈与 Diff 重建。脱敏发生在实际推理之后。",
        f"- [v4 先行提交]({v4.REPO}/commit/{v4.PROTOCOL_COMMIT})的协议摘要为 `{harness['harness_sha256']}`。"
        f"本轮 CPython {cohort['python']}，归档 SHA‑256 为 `{harness['archive_sha256']}`。",
        f"- Git 提交时间为 `{harness['protocol_at']}`，首个请求开始于 `{harness['first_request_at']}`。"
        "按 UTC 核对两组的六批记录，每次请求耗时都计入对应批次，前一批全部完成评判后才开始下一批。"
        "时间戳可以核对记录的一致性，不能独立证明推理来源。",
        "- [原始两组](../backend/benchmark/experiments/loopback.json) · [结构化函数体](../backend/benchmark/experiments/structured.json)"
        " · [v4 两批完整回执](../backend/benchmark/experiments/v4_harness.json)。"
        "使用 Python 和 Node.js 运行 `python -m backend.benchmark.model_report --check`，"
        "可核验源片段、输入、转换结果并复算总表。离线核对不调用模型或执行归档代码。",
        "",
        "### 用真实 pytest 再跑相同补丁",
        "",
        "[复验脚本](../scripts/replay_v4.py)使用归档回答和固定的转换器，在新副本比对基线、每轮测试名单、"
        "回归、回滚和独立补验。它不会向模型重发请求，也不会写入成绩。"
        "下列可选命令会执行候选代码，仅适用于已逐份审阅补丁的可信隔离环境。"
        "先按[复现约定](V4_HARNESS_PROTOCOL.md#独立复现)准备解释器与上游输入。无需模型服务。",
        "",
        "```powershell",
        f'$Reviewed = "{harness["archive_sha256"]}"',
        ".venv/Scripts/python.exe -m scripts.replay_v4 --group projects --reviewed-sha256 $Reviewed",
        ".local/v4/py312/Scripts/python.exe -m scripts.replay_v4 --group quixbugs --source .local/v3/public-source --reviewed-sha256 $Reviewed",
        "```",
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = model_data()
    harness = v4.supplement()
    content = document(data, harness)
    if args.check:
        if DOC.read_text(encoding="utf-8") != content:
            raise RuntimeError("Stale supplementary model report")
    else:
        write(DOC, content)
    for cohort in ("projects", "quixbugs"):
        metrics = harness[cohort]["metrics"]
        print(
            "v4",
            cohort,
            metrics["proposed"],
            "requests",
            metrics["solved"],
            "solved",
            metrics["accepted"],
            "accepted",
        )
    for name, arm in data["arms"].items():
        print(name, arm["metrics"]["proposed"], "requests", arm["metrics"]["solved"], "solved")


if __name__ == "__main__":
    main()
