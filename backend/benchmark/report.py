"""Generate tables and keep manually reviewed case notes under version control."""

from __future__ import annotations

import json
from pathlib import Path

from backend.graph.types import STRATEGIES

from .localization import table as location_table
from .metrics import summarize

ARMS = {
    "reference": "完整 v2",
    "v1-edits": "替换为 v1 候选与评分",
    "v1-retrieval": "替换为 v1 索引与排序",
    "no-calls": "移除调用边",
    "no-trace": "去掉失败线索",
    "no-exploration": "重试不扩展检索",
}


def control_table(result: dict, path: Path) -> list[str]:
    if not path.is_file() or "v2" not in result["versions"]:
        return []
    data = json.loads(path.read_bytes())
    if data["source_sha256"] != result["source_sha256"]:
        return []
    arms = data["arms"]
    reference = arms["reference"]["metrics"]
    if reference != result["versions"]["v2"]["metrics"][STRATEGIES[-1]]:
        return []
    lines = [
        "",
        "## 逐项替换组件的对照实验",
        "",
        "使用同一份代码和三轮预算，每次只改变表中列出的机制。"
        "为便于在节点边界调整输入，实验使用 Python 驱动。"
        "第一行重新执行全部用例，并逐题校验与 LangGraph 的候选、测试 ID 和回滚结果一致。",
        "",
        "|实验条件|首轮通过|三轮内通过|曾回归|平均尝试|较完整组少通过|",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key, label in ARMS.items():
        m = arms[key]["metrics"]
        lines.append(
            f"|{label}|{m['solved_first']}|{m['solved']}|{m['regressions']}|"
            f"{m['avg_attempts']:.2f}|{reference['solved'] - m['solved']}|"
        )
    lines.extend(
        [
            "",
            "移除调用边仍保留符号 BM25 检索。去掉失败线索仍会排除已经试过的补丁。"
            "不扩展检索时保留错误提示，但不优先未看过的函数。各项可能相互作用，差值不可相加。"
            "逐题记录见 [controls.json](../backend/benchmark/controls.json)。"
            "运行 `python -m backend.benchmark.controls --check` 可复验。",
        ]
    )
    return lines


def paired(result: dict) -> list[str]:
    if "v2" not in result["versions"] or "v1" not in result["versions"]:
        return []
    first, second = (result["versions"][v]["runs"] for v in ("v1", "v2"))
    s = STRATEGIES[-1]
    lines = [
        "",
        "## 开发题与新增题分开看",
        "",
        "首批 001–025 用于检查错误和调整规则。提交 "
        "[760782a](https://github.com/eason20050822/repopilot-coding-agent/commit/760782a84b1dee79ebf2fec84b6ed37732cc1a76)"
        " 固定了 v2 算法。之后新增的题目由未读取求解器的独立智能体编写。两组均为自建题，样本量有限。",
        "",
        "|题组|版本|完整组首轮通过|三轮内通过|引发回归的题数|实际回滚次数|",
        "|---|---|---:|---:|---:|---:|",
    ]
    for partition, label in ((True, "开发题"), (False, "新增题")):
        for name, runs in (("v1", first), ("v2", second)):
            sample = {k: v for k, v in runs.items() if (int(k) <= 25) == partition}
            if not sample:
                continue
            m = summarize(sample)[s]
            reverted = sum(a["rolled_back"] for r in sample.values() for a in r[s]["attempts"])
            lines.append(
                f"|{label}|{name}|{m['solved_first']}/{len(sample)}|"
                f"{m['solved']}/{len(sample)} ({m['pass3']:.2f}%)|{m['regressions']}|{reverted}|"
            )
    v1 = {k for k in first if first[k][s]["status"] == "passed"}
    v2 = {k for k in second if second[k][s]["status"] == "passed"}
    delta = (
        result["versions"]["v2"]["metrics"][s]["pass3"]
        - result["versions"]["v1"]["metrics"][s]["pass3"]
    )
    lines.extend(
        [
            "",
            f"逐题配对后，完整组 Pass@3 变化 {delta:+.2f} 个百分点。两版均通过 {len(v1 & v2)} 题，"
            f"仅 v2 通过 {len(v2 - v1)} 题，仅 v1 通过 {len(v1 - v2)} 题，两版均未通过 {len(set(first) - v1 - v2)} 题。",
            "",
            "v2 新通过的编号为 " + ("、".join(sorted(v2 - v1)) or "无") + "。"
            "v2 仍未通过的编号为 " + ("、".join(sorted(set(first) - v2)) or "无") + "。",
        ]
    )
    return lines


def render(
    result: dict, *, controls_path: Path | None = None, locations: dict | None = None
) -> str:
    n = len(result["cases"])
    lines = [
        "# RepoPilot 微型 SWE-bench 评测",
        "",
        "> 这里保留 v1、v2 在原 40 题上的历史成绩。当前版本的 30 题冻结后盲测、"
        "旧 15 题逐题复盘和对照实验见 [v3 报告](V3_REPORT.md)。",
        "",
        f"在 {n} 个独立的 Python 微型工程中，每种策略都从全新副本开始，使用真实 pytest 验收。"
        "这是自建的定向回归集，未使用官方 SWE-bench 数据，分数不能外推到开源仓库。",
        "",
        f"生成时间 {result['generated_at']}。运行环境 "
        + " · ".join(f"{k} {v}" for k, v in result["environment"].items())
        + "。",
        "",
        f"题库内容 SHA-256 `{result['source_sha256']}`。",
        "",
        "## 三种策略的结果",
        "",
        "|版本|策略|首轮通过|三轮内通过|曾引入回归|平均尝试|补丁语法合法|上下文节省|",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for v, exp in result["versions"].items():
        for s in STRATEGIES:
            m = exp["metrics"][s]
            lines.append(
                f"|{v}|{s}|{m['solved_first']}/{n} ({m['pass1']:.2f}%)|"
                f"{m['solved']}/{n} ({m['pass3']:.2f}%)|{m['regression_rate']:.2f}%|"
                f"{m['avg_attempts']:.2f}|{m['syntax_rate']:.2f}%|{m['token_saving']:.2f}%|"
            )
    lines.extend(paired(result))
    controls_path = (controls_path or Path(__file__).with_name("controls.json")).resolve()
    lines.extend(control_table(result, controls_path))
    if locations is None:
        path = controls_path.parents[2] / "frontend/public/data/localization.json"
        if path.is_file():
            locations = json.loads(path.read_bytes())
    if locations and locations["versions"].keys() == result["versions"].keys():
        lines.extend(location_table(result, locations))
    lines.extend(
        [
            "",
            "## 怎样读指标",
            "",
            "- Pass@1 和 Pass@3 是固定策略在第 1 次和最多 3 次内通过整套测试的题目比例。"
            "这里没有随机采样。两种单轮策略只提交一次，所以两列相同。",
            "- 三组都运行基线以核算回归。单文件组仅按文件名与源码词项选一个文件。"
            "SingleShot-AST 使用符号检索。完整组允许根据失败输出重新检索并更换补丁。"
            "本地补丁合成器只读取生产代码片段、问题描述和允许的反馈。",
            "- v1 在排序之后排除测试文件，测试符号仍会间接影响词频。v2 在排序前排除测试符号。"
            "完整 v2 还从复现日志提取失败测试名、异常类型和生产代码栈帧。"
            "两版都不把验收文件作为补丁目标。034 的异步测试在初次超时后补了等待上限，"
            "断言与生产代码保持原样。两版使用相同的限时测试重新测量。",
            "- 回归破坏率按题统计，只要任意一轮丢失原先通过的测试就计入，包含回滚前的错误。"
            "每题平均尝试数包含没有候选的 0 轮题。语法合法率的分母是生成的补丁数，"
            "分子是通过精确应用且所有修改文件均可编译的补丁数。",
            "- 上下文节省按每题最后一轮选中片段和紧凑符号表占完整生产代码的比例求均值。"
            "按最长 8 个字符的字母数字串、标点与中文单字估算，不计测试、问题描述、反馈或多轮累计消耗。"
            "这项代理指标不代表厂商 API 计费。负值表示小项目中额外元数据反而增加上下文。",
            "",
            "## 可复现实验",
            "",
            "```powershell",
            "python -m backend.benchmark.run_swe_eval",
            "```",
            "",
            "逐轮数据在 [results.json](../backend/benchmark/results.json)。"
            "下表中数字表示首次通过的轮次，× 表示未通过。",
            "",
        ]
    )
    versions = list(result["versions"])
    lines.extend(
        [
            "|题号|类别|问题|" + "|".join(f"{v} 单文件|{v} AST|{v} 完整" for v in versions) + "|",
            "|---|---|---|" + "---:|" * (len(versions) * 3),
        ]
    )
    for case in result["cases"]:
        cells = []
        for exp in result["versions"].values():
            for s in STRATEGIES:
                record = exp["runs"][case["id"]][s]
                cells.append(str(len(record["attempts"])) if record["status"] == "passed" else "×")
        lines.append(f"|{case['id']}|{case['category']}|{case['title']}|" + "|".join(cells) + "|")
    notes = Path(__file__).with_name("case_notes.md")
    if notes.is_file() and "v2" in versions:
        # Notes live alongside the raw results. Rebase their relative links
        # when embedding them in docs/SWE_BENCH_REPORT.md.
        body = notes.read_text(encoding="utf-8").strip()
        lines.extend(["", body.replace("](./", "](../backend/benchmark/")])
    return "\n".join(lines) + "\n"
