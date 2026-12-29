"""Post-hoc diagnostic evidence. This module never generates or scores a repair."""

from __future__ import annotations

import json
import re
from pathlib import Path

from backend.config import PROJECT

from . import transfer, transfer_acceptance, transfer_probes
from . import v4_results as v4
from .freeze import HERE
from .generalization import SPLITS
from .v3_analysis import FULL, STORE
from .verify_patches import digest

TRANSFER_REPORT = PROJECT / "docs/TRANSFER_RESULTS.md"
UPSTREAM = "https://github.com/jkoppel/QuixBugs/tree/" + transfer.COMMIT
ARMS = {"v2": "v2", "v3": "v3", "body": "结构化模型"}
POOLS = {
    "extension": ("v2", "candidate_audit.json"),
    "blind": ("v3", "blind_candidates.json"),
}


def read(path: Path):
    return json.loads(path.read_bytes())


def validate_candidate(case: str, item: dict, reference: dict, calls: int) -> dict:
    result = item["result"]
    status = result["status"]
    key = item["sha256"]
    winner = status == "passed"
    if (
        key != digest(item["diff"])
        or not item["diff"]
        or winner != ("acceptance" in item)
        or not item["ranks"]
        and not (item["tried"] and item["rule"] == "combine-progress")
        or any(not (1 <= t <= calls and rank >= 1) for t, rank, _ in item["ranks"])
    ):
        raise RuntimeError("Invalid candidate identity or provenance")
    passed, failed = set(result["passed"]), set(result["failed"])
    expected = set(reference["baseline_passed"] + reference["baseline_failed"])
    code = result["returncode"]
    if (
        result["skipped"]
        or passed.intersection(failed)
        or code not in (0, 1, 2, 124)
        or (code == 0) != winner
        or (code == 124) != (status == "timeout")
        or (code in (1, 2)) != (status == "failed")
        or code in (0, 1)
        and passed | failed != expected
        or code == 2
        and not any("::" not in name for name in failed)
        or winner
        and (failed or passed != expected)
        or not winner
        and not failed
        and code != 124
        or sorted(set(reference["baseline_passed"]) - passed) != result["regressions"]
    ):
        raise RuntimeError("Candidate outcome contradicts recorded tests")
    if item["tried"]:
        step = next(a for a in reference["attempts"] if a["diff"] == item["diff"])
        if (
            step["passed"] != winner
            or sorted(step["failures"]) != result["failed"]
            or sorted(step["regressions"]) != result["regressions"]
            or (step["detail"] == "pytest timeout") != (status == "timeout")
        ):
            raise RuntimeError("Primary repair did not reproduce")
    extra = None
    if winner:
        checked = item["acceptance"]
        tests = (HERE / f"acceptance/test_{case}.py").read_text(encoding="utf-8")
        if (
            checked["case_id"] != case
            or checked["diff_sha256"] != key
            or checked["extra_sha256"] != digest(tests)
            or checked["original_count"] != len(expected)
            or not checked["additional"]
            or any(
                not set(checked[k]) <= set(checked["additional"])
                for k in ("failed_before", "failed_after")
            )
        ):
            raise RuntimeError("Candidate acceptance does not match this patch")
        extra = {"tests": len(checked["additional"]), "failed": len(checked["failed_after"])}
    return {
        "sha256": key,
        "diff": item["diff"],
        "tried": item["tried"],
        "target": item["target"],
        "rule": item["rule"],
        "ranks": item["ranks"],
        "status": "collection" if code == 2 else status,
        "passed": len(passed),
        "failed": sorted(failed),
        "regressions": len(result["regressions"]),
        "extra": extra,
    }


def candidate_group(study: dict, group: str, experiment: dict) -> dict:
    version, filename = POOLS[group]
    if (
        any(
            experiment[k] != study[k]
            for k in ("solver_sha256", "blind_sha256", "freeze_commit", "source_sha256")
        )
        or list(experiment["runs"]) != SPLITS[group]
    ):
        raise RuntimeError("Candidate archive differs from frozen study")
    rows = {}
    for case, batch in experiment["runs"].items():
        reference = study["versions"][version]["runs"][case][FULL]
        steps = {a["diff"] for a in reference["attempts"]}
        items = batch["candidates"]
        if (
            not len(steps) <= batch["retrievals"] <= 3
            or len({i["diff"] for i in items}) != len(items)
            or {i["diff"] for i in items if i["tried"]} != steps
        ):
            raise RuntimeError(f"Missing or duplicate proposal for {case}")
        rows[case] = [validate_candidate(case, c, reference, batch["retrievals"]) for c in items]
    proposals = [c for batch in rows.values() for c in batch]
    return {
        "version": version,
        "archive": filename,
        "total": len(proposals),
        "tried": sum(c["tried"] for c in proposals),
        "timeout": sum(c["status"] == "timeout" for c in proposals),
        "collection": sum(c["status"] == "collection" for c in proposals),
        "original": sum(c["status"] == "passed" for c in proposals),
        "accepted": sum(c["extra"] is not None and not c["extra"]["failed"] for c in proposals),
        "runs": rows,
    }


def candidate_data(study: dict) -> dict:
    return {
        group: candidate_group(study, group, read(STORE / filename)["experiment"])
        for group, (_, filename) in POOLS.items()
    }


def validate_transfer(study: dict, audit: dict, probes: dict) -> dict:
    identity = transfer.identity()
    if (
        any(data["identity"] != identity for data in (study, audit, probes))
        or tuple(study["arms"]) != transfer.METHODS
        or not study["python"].startswith("3.12.")
    ):
        raise RuntimeError("Unexpected external study or protocol")
    base = study["arms"]["v2"]["runs"]
    counts = {
        k: sum(len(r["baseline"][k]) for r in base.values())
        for k in ("passed", "failed", "skipped")
    }
    if len(base) != 22 or sum(counts.values()) != 168 or counts["skipped"] != 2:
        raise RuntimeError("Incomplete upstream test suite")
    expected = transfer_acceptance.winners(study)
    checked = {}
    for item in audit["rows"]:
        name = item["name"]
        key = (name, item["sha256"])
        if (
            expected.pop(key, None) != item["methods"]
            or item["extra_sha256"] != digest(transfer_acceptance.extra_source(name))
            or item["passed_before"]
            or item["line_limit_after"]
            and item["passed_after"]
        ):
            raise RuntimeError("Extra verification does not match transfer patch")
        for mode in item["methods"]:
            checked[mode, name] = item["passed_after"]
    if expected:
        raise RuntimeError("Missing post-study property checks")
    rows = {
        k: {
            "active": len(v["baseline"]["passed"] + v["baseline"]["failed"]),
            "skipped": len(v["baseline"]["skipped"]),
        }
        for k, v in base.items()
    }
    metrics = {}
    for mode, arm in study["arms"].items():
        summary = transfer.summarize(arm["runs"])
        if summary != arm["metrics"] or arm["runs"].keys() != base.keys() or summary["clean"]:
            raise RuntimeError("Unexpected transfer totals")
        for name, run in arm["runs"].items():
            steps = run["attempts"]
            if (
                any(run[k] != base[name][k] for k in ("spec_sha256", "baseline"))
                or not run["baseline"]["failed"]
                or run["status"] not in ("passed", "failed", "rejected")
                or not len(steps) <= 3
                or run["pytest"] != 1 + sum(a["compiled"] for a in steps)
                or any(a["passed"] for a in steps[:-1])
                or bool(steps and steps[-1]["passed"]) != (run["status"] == "passed")
            ):
                raise RuntimeError("External run or baseline mismatch")
            for step in steps:
                if (
                    not re.fullmatch("[a-f0-9]{64}", step["sha256"])
                    or step["compiled"]
                    and not step["applied"]
                    or step["rolled_back"] != (step["applied"] and not step["passed"])
                    or step["passed"]
                    and (step["failed"] or step["regressions"] or step["timeout"])
                    or (mode == "body") != ("model" in step)
                    or mode == "body"
                    and step["applied"]
                    and step["model"]["review"] != "approve"
                ):
                    raise RuntimeError("Invalid external attempt")
            rows[name][mode] = {
                "attempts": len(steps),
                "passed": run["status"] == "passed",
                "accepted": checked.get((mode, name)),
            }
        metrics[mode] = {
            **summary,
            "solved": len(summary["passed"]),
            "accepted": sum(checked.get((mode, k), False) for k in base),
        }
    losses = set(metrics["v2"]["passed"]) - set(metrics["v3"]["passed"])
    if probes["loss"].keys() != losses:
        raise RuntimeError("Unexplained transfer loss")
    ranks = {}
    for name, batches in probes["loss"].items():
        target = base[name]["attempts"][-1]["sha256"]
        ranks[name] = [next(r["rank"] for r in b if r["sha256"] == target) for b in batches]
    for item in probes["unguarded"]:
        run = study["arms"]["body"]["runs"][item["name"]]
        if (
            item["sha256"]
            not in {a["sha256"] for a in run["attempts"] if a["failed"] == 1 and a["compiled"]}
            or item["original"] != run["baseline"]
            or item["patched"]["skipped"] != item["original"]["skipped"]
            or item["patched"]["failed"]
            or item["patched"]["passed"]
            != sorted(item["original"]["failed"] + item["original"]["passed"])
        ):
            raise RuntimeError("Guard diagnostic does not match archived run")
    return {
        "upstream": UPSTREAM,
        "commit": transfer.COMMIT,
        "python": study["python"],
        "counts": counts,
        "arms": metrics,
        "runs": rows,
        "ranks": ranks,
        "patches": len(audit["rows"]),
        "accepted": sum(r["passed_after"] for r in audit["rows"]),
    }


def transfer_data() -> dict:
    return validate_transfer(
        read(transfer.ARCHIVE), read(transfer_acceptance.OUTPUT), read(transfer_probes.OUTPUT)
    )


def public_document(data: dict, harness: dict | None = None) -> str:
    harness = harness or v4.supplement()
    study = harness["quixbugs"]
    if data["commit"] != harness["quix_commit"] or list(study["runs"]) != list(data["runs"]):
        raise ValueError("Different QuixBugs input series")
    metrics = study["metrics"]
    prior = {k for k, row in data["runs"].items() if row["body"]["passed"]}
    current = {k for k, row in study["runs"].items() if row["passed"]}
    changed = {k for k, row in study["runs"].items() if row["passed"] and not row["accepted"]}
    counts = data["counts"]
    parts = [
        "# 跨来源复核 · QuixBugs 的 22 个 Python 项目",
        "",
        f"[打开跨来源看板]({v4.DASHBOARD}quixbugs) · [返回文档目录](README.md)",
        "",
        f"**同一份 7B 权重，结构化函数体通过原测试 10/22、补验 9/22。"
        f"v4 行级编辑通过原测试 {metrics['solved']}/22、补验 {metrics['accepted']}/22。**",
        "",
        "历史结构化模型在自建题上通过 0/30。本地 v3 在公开样本上比 v2 少通过一道。"
        "项目结构、提示、断言强度和训练材料的差异都可能影响结果，无法单独归因。"
        "这些项目长期公开，模型可能见过。不能把它们合入盲测，也不能把子集分数称作完整基准成绩。",
        "",
        f"[上游固定提交]({UPSTREAM}) · [预先登记的选择和执行方式](TRANSFER_PROTOCOL.md) · "
        "[模型在 30 道自建题上的结果](LOCAL_MODEL_RESULTS.md) · [主报告](V3_REPORT.md)",
        "",
        f"用 CPython {data['python']} 运行。对 22 份上游 JSON 表计 168 项原测试。"
        f"每组基线通过 {counts['passed']} 项、失败 {counts['failed']} 项、沿用上游默认跳过 {counts['skipped']} 项。"
        "每份提案在副本中验证，成功要求全部未跳过项通过、跳过列表不变。"
        "v2、v3 两组共 44 次完整流程又独立重跑了一次，逐轮补丁摘要、测试结果与记录一致。",
        "",
        "|方法|首轮通过|最多三轮|通过追加检查|提案|编译通过|回滚|曾回归的项目|pytest 次数|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for mode, title in ARMS.items():
        row = data["arms"][mode]
        parts.append(
            f"|{title}|{row['first']}/22|{row['solved']}/22|{row['accepted']}/{row['solved']}|"
            f"{row['proposed']}|{row['compiled']}|{row['rolled_back']}|{row['regressions']}|{row['pytest']}|"
        )
    audit = f"{metrics['accepted']}/{metrics['solved']}" if metrics["solved"] else "未触发"
    parts.append(
        f"|{v4.TITLE}|{metrics['first']}/22|{metrics['solved']}/22|{audit}|{metrics['proposed']}|"
        f"{metrics['compiled']}|{metrics['rollbacks']}|{metrics['regressions']}|{metrics['pytest']}|"
    )
    parts += [
        "",
        "表中结构化模型沿用 v3 的远程路径、固定权重、本机服务与函数体适配器。"
        "所有可应用的模型补丁均按内容摘要逐份审阅，未应用的回答也消耗一轮。"
        "模型回归少的一部分原因是有些输出无法执行。项目很小，不能用于推断多模块项目的效果。",
        "",
        "## 同模型逐项目对照",
        "",
        f"两个协议都通过原测试的程序有 {len(prior & current)} 个。"
        "以下按配对项目列出两边的差异。补验以实际通过原测试的补丁为对象。",
        "",
        "- 仅 v4 通过原测试的项目为 " + ("、".join(sorted(current - prior)) or "无") + "。",
        "- 仅结构化函数体通过原测试的项目为 " + ("、".join(sorted(prior - current)) or "无") + "。",
        (
            "- v4 原测通过但补验失败的项目为 " + "、".join(sorted(changed)) + "。"
            if changed
            else "- v4 通过原测试的补丁全部通过追加检查。"
        ),
        "",
        f"v4 在 CPython {study['python']} 上共收到 {metrics['proposed']} 份回答，"
        f"{metrics['ready']} 份通过预检，{metrics['applied']} 份实际应用，{metrics['tested']} 个项目进入测试。"
        f"累计输入 {metrics['prompt_tokens']:,}、输出 {metrics['completion_tokens']:,} token，"
        f"请求合计 {metrics['inference_ms'] / 1000:.3f} 秒。" + v4.outcomes(study),
        "",
        "以下逐轮列出 v4 的回答去向。修复过原失败项与发生回归可能同时出现。",
        "",
        *v4.rounds(study),
        "",
        f"v4 的 {metrics['duplicate']} 次重复补丁都占用了预算，两次重试没有增加修通数。"
        "在同一区间按模型原答保留空格，仅做内存语法对照，"
        f"发现 {len(harness['public_lost_indentation'])} 份回答原缩进能编译而清洗后不能编译。"
        "这些原缩进版本未运行测试，未补计得分。具体项目及轮次如下。",
        "",
        "、".join(f"`{key}`" for key in harness["public_lost_indentation"]),
        "",
        "## 每个项目的结果",
        "",
        "前三组列中数字为实际提案轮数。通过表示原测试与新增检查均通过，验收失败表示只通过原测试。"
        "没有候选的项目仍保留在分母。",
        "",
        "|项目|执行测试|跳过|v2|v3|结构化模型|v4 逐轮结果|v4 复盘|",
        "|---|---:|---:|---|---|---|---|---|",
    ]
    for name, row in data["runs"].items():
        cells = []
        for arm in ARMS:
            step = row[arm]
            status = "无候选" if not step["attempts"] else "失败"
            if step["passed"]:
                status = "通过" if step["accepted"] else "验收失败"
            cells.append(f"{status} · {step['attempts']}")
        item = study["runs"][name]
        parts.append(
            f"|[`{name}`]({v4.DASHBOARD}quixbugs&program={name})|"
            f"{row['active']}|{row['skipped']}|{'|'.join(cells)}|{v4.timeline(item)}|{item['note']}|"
        )
    rank = "、".join(map(str, data["ranks"]["find_first_in_sorted"]))
    parts += [
        "",
        "## 三个容易读错的结果",
        "",
        "### 找到正确函数仍然选错修改位置",
        "",
        "在 `find_first_in_sorted` 中，右端初值是数组长度。v2 第二轮收紧循环边界，通过原测试与新增的枚举检查。"
        f"v3 三轮都生成了相同摘要的正确补丁，去重前分别排在第 {rank} 位。"
        "第 5 行循环和第 11 行分支都被 3 个失败用例与 4 个成功用例经过。"
        "首轮分支修改得 29 分，循环修改只得 16 分。分支发生回归后，同函数同类操作的分数也下降。"
        "三轮最终先后尝试分支、布尔连接和偏移修改，全部失败。这里有明确的排序损失。",
        "",
        "### 原测试不足以排除不收敛",
        "",
        f"早期三组去重后共有 {data['patches']} 份成功补丁，{data['accepted']} 份通过新增性质检查。"
        "每组检查都在模型和规则执行结束后才编写，先在原项目上验证会失败，再检查成功补丁。"
        "覆盖重复值、短序列枚举、空输入、表达式优先级、嵌套结构和空格保留等行为。"
        "模型对 `wrap` 的补丁补上了最后一段文本，原有 5 项测试全部通过。"
        "但在窄列宽且剩余字符串以空格开头时，切分点可以为零。下一轮仍收到同一串输入，"
        "附加检查触发了生产代码行事件上限。原测试成绩照录，追加验收失败。",
        "",
        "### 运行预算也会排除正确但昂贵的实现",
        "",
        "在 `levenshtein` 上，一份经审阅的递归修改只有一项因行事件上限失败。"
        "另取副本，取消行事件保护但保留 30 秒墙钟超时，原始实现仍失败 5 项，"
        "同一补丁通过 6 项、跳过 1 项。该检查只说明对资源限制的敏感性，没有补计为第 11 题。",
        "",
        "## 核查与复现",
        "",
        "[66 次运行与摘要](../backend/benchmark/experiments/transfer.json) · "
        "[新增检查](../backend/benchmark/transfer_checks.py) · "
        "[检查结果](../backend/benchmark/experiments/transfer_acceptance.json) · "
        "[候选排名和资源限制复查](../backend/benchmark/experiments/transfer_probes.json)",
        "",
        "[v4 预注册](V4_HARNESS_PROTOCOL.md) · [额外十组性质](../backend/benchmark/v4_properties.py) · "
        "[v4 原始回执与上游 MIT 许可](../backend/benchmark/experiments/v4_harness.json)。"
        "v4 在推理前固定全部 22 组检查，全部推理结束后只对原测试优胜补丁追加验收。"
        "运行 `python -m backend.benchmark.v3_report --check` 可离线核对该表与归档。",
        "",
        "早期三组按[协议](TRANSFER_PROTOCOL.md)获取固定上游源码，在 CPython 3.12 下运行 "
        "`python -m backend.benchmark.transfer --source .local/QuixBugs --check` 复核两组本地规则。"
        "早期三组公开记录只存上游身份、测试结果、候选元数据和内容摘要，未发布第三方项目副本与外部模型的完整原始会话。"
        "模型生成未承诺逐字确定性，公开摘要可核对归档，无法由摘要还原补丁。"
        "独立模型复跑应单列结果。只有保留了相同摘要且已审阅的本机原始记录，才能用 "
        "`python -m backend.benchmark.transfer_acceptance --source .local/QuixBugs --records .local/transfer --check` "
        "直接核验全部成功补丁。用于采集排名与检查预算的[脚本](../backend/benchmark/transfer_probes.py)"
        "对取消行事件保护的补丁额外要求提供已审阅的 SHA-256。主报告与看板生成不执行外部代码。",
        "",
    ]
    return "\n".join(parts)
