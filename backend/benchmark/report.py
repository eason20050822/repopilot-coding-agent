"""Generate tables and keep manually reviewed case notes under version control."""

from __future__ import annotations

from pathlib import Path

from backend.graph.types import STRATEGIES


def render(result: dict) -> str:
    n = len(result["cases"])
    lines = [
        "# RepoPilot 微型 SWE-bench 评测",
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
        lines.extend(["", notes.read_text(encoding="utf-8").strip()])
    return "\n".join(lines) + "\n"
