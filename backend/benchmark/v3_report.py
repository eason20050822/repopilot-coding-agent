"""Render the public v3 study, casebook and dashboard from audited archives."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from backend.config import PROJECT
from backend.graph.types import STRATEGIES

from .catalog import lookup
from .extra_report import TRANSFER_REPORT, candidate_data, public_document, transfer_data
from .freeze import SEAL
from .generalization import SPLITS, VERSIONS
from .model_report import DOC as MODEL_REPORT
from .model_report import document, model_data
from .run_swe_eval import write
from .v3_analysis import CATEGORIES, FULL, SIZES, WEB, assemble, paired
from .v4_results import supplement

REPORT = PROJECT / "docs/V3_REPORT.md"
CASEBOOK = REPORT.with_name("V3_CASEBOOK.md")
DASHBOARD = WEB / "diagnostics.json"
SITE = "https://eason20050822.github.io/repopilot-coding-agent/"
SOURCE = "https://github.com/eason20050822/repopilot-coding-agent"
SAMPLES = {
    **SIZES,
    "local": "盲测 · 局部缺陷",
    "combined": "盲测 · 组合行为",
    "development": "开发集合计",
}
LABELS = dict(zip(STRATEGIES, ("单文件", "单轮 AST", "完整流程"), strict=True))


def case_ids(ids: list[str]) -> str:
    return "、".join(ids) if ids else "无"


def pool_line(pool: dict, case: str) -> str:
    rows = pool["runs"][case]
    tried = sum(row["tried"] for row in rows)
    passed = [r for r in rows if r["status"] == "passed"]
    valid = sum(not r["extra"]["failed"] for r in passed)
    timeouts = sum(r["status"] == "timeout" for r in rows)
    errors = sum(r["status"] == "collection" for r in rows)
    details = f"其中 {timeouts} 份超时。" if timeouts else ""
    if errors:
        details += f"其中 {errors} 份导致测试收集失败。"
    for r in passed:
        order = "三轮内试过" if r["tried"] else "仅事后测试"
        details += f" `{r['rule']}`（{order}）的补充检查有 {r['extra']['failed']}/{r['extra']['tests']} 项失败。"
    return (
        f"**事后候选检查 · {pool['version']}**　共 {len(rows)} 份不同补丁，原流程试过 {tried} 份，"
        f"另外检查 {len(rows) - tried} 份。{len(passed)} 份通过原测试，{valid} 份同时通过补充验收。{details}"
    )


def casebook(result: dict, locations: dict, data: dict) -> str:
    lines = [
        "# 逐题复盘 · 旧新增 15 题与冻结后 30 题",
        "",
        "[返回总报告](V3_REPORT.md) · [打开交互看板](" + SITE + "#/eval)",
        "",
        "每条列出完整流程的实际提案、回滚与补充验收。诊断文字依据实际代码、补丁与测试复核后撰写，"
        "不传入求解器。参考函数是出题者标注的一个合理位置，其他修复点也可能成立。",
        "",
    ]
    titles = {c["id"]: c["title"] for c in result["cases"]}
    for group in ("extension", "blind"):
        lines += ["## " + SIZES[group], ""]
        for i in SPLITS[group]:
            review = data["reviews"][i]
            label = locations["labels"][i]
            source = lookup(i)[1].relative_to(PROJECT).as_posix()
            lines += [
                f"### {i} · {titles[i]}",
                "",
                f"**关键约束**　{review['invariant']}",
                "",
                f"参考位置 `{label['target']}`。{label['why']}",
                "",
                f"[原始工程](../{source}/) · [独立验收](../backend/benchmark/acceptance/test_{i}.py) · "
                f"[打开本题]({SITE}#/eval?group={group}&version=v3&case={i})",
                "",
                "|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|",
                "|---|---:|---|---:|",
            ]
            for version in ("v2", "v3"):
                report = result["versions"][version]["runs"][i][FULL]
                first = locations["versions"][version][i]["rankings"][0]
                rank = first.index(label["target"]) + 1 if label["target"] in first else "未命中"
                attempts = []
                for a in report["attempts"]:
                    state = "通过" if a["passed"] else "回滚" if a["rolled_back"] else "拦截"
                    if a["detail"] == "pytest timeout":
                        state = "超时回滚"
                    if a["regressions"]:
                        state += f"（回归 {len(a['regressions'])}）"
                    attempts.append(f"`{a['target']}` · `{a['rule']}` {state}")
                attempt_text = "<br>".join(attempts) or "无候选"
                extra = data["accepted"][version].get(i)
                mark = (
                    f"{extra['tests'] - extra['failed']}/{extra['tests']}"
                    if extra
                    else "无成功补丁"
                )
                url = SITE + f"#/repair?case={i}&version={version}"
                lines.append(f"|[{version}]({url})|{rank}|{attempt_text}|{mark}|")
            lines += [
                "",
                f"**v2**　{review['v2']}",
                "",
                f"**v3**　{review['v3']}",
                "",
                f"**补充检查覆盖的行为**　{review['check']}",
                "",
                pool_line(data["pools"][group], i),
                "",
            ]
    return "\n".join(lines)


def primary(result: dict, data: dict) -> list[str]:
    scores = result["split_metrics"]
    main = scores["blind"]
    v2, v3 = (main[v][FULL] for v in ("v2", "v3"))
    delta = data["paired"]
    low, high = data["intervals"]["v3"]
    extra = data["acceptance_groups"]["blind"]
    return [
        "# RepoPilot-Agent v3 · 冻结后泛化评测",
        "",
        f"新盲测 30 道，完整流程从 **v2 的 {v2['solved']}/30** 到 **v3 的 {v3['solved']}/30**"
        f"（{v3['pass3']}%，变化 {delta['delta']:+.2f} 个百分点）。"
        f"其中 {v3['solved_first']} 道首轮通过，{v3['regressions']} 道至少一次破坏已有通过项。"
        f"通过原测试后，另有 {extra['v3_accepted']}/{extra['v3_full']} 个成功补丁通过全部补充验收。",
        "",
        f"v3 的 Wilson 95% 区间为 {low}%–{high}%。这批自建题只有 30 个小项目，部分共享相近机制。"
        "该区间只是将项目近似视为独立样本时的描述。题库没有随机抽自生产环境，分数不代表官方 SWE-bench、"
        "大型代码库或远程大模型的表现。",
        "",
        "[交互看板](" + SITE + "#/eval) · [逐题原因与验证](V3_CASEBOOK.md) · "
        "[预先约定的指标](V3_PROTOCOL.md) · [相近机制](V3_FAMILIES.md) · [历史实验](SWE_BENCH_REPORT.md)",
        "",
        "## 先确认开发集和盲测的边界",
        "",
        "001–025 是原开发题。026–040 在 v2 冻结后编写，后来用于分析 v2 故障、开发 v3。"
        "这 40 题的修复率和输入变体只衡量已见样本与抗扰动表现。"
        "041–070 由三个隔离上下文在求解器冻结后各自编写 10 题，所有项目全数纳入。"
        "出题者和开发者可能来自同一模型家族。",
        "",
        "|题组|版本|Pass@1|Pass@3|曾回归|提案数|平均提案|语法合法|上下文节省估算|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        *[
            score_row(group, v, scores[key][v][FULL])
            for key, group in SAMPLES.items()
            for v in VERSIONS
        ],
        *[score_row("混合汇总", v, result["versions"][v]["metrics"][FULL]) for v in VERSIONS],
        "",
        "Pass@1 和 Pass@3 以第一个和前三个已验证补丁内通过全部原始测试计分。无候选也留在分母中。"
        "回归包括已回滚的错误补丁，也包括超时导致原有通过项未报告的情况。"
        "语法合法率按提案计算。上下文仅比较最后一轮生产片段和静态摘要相对完整生产代码的长度估算，"
        "不计前几轮、问题、运行诊断和完整提示词，不能换算 API 账单。",
        "",
        "## 同题配对与样本相关性",
        "",
        f"- v3 新通过 {len(delta['gained'])} 题，题号为 {case_ids(delta['gained'])}。",
        f"- v3 失去 {len(delta['lost'])} 题，题号为 {case_ids(delta['lost'])}。",
        f"- 两版共同通过 {len(delta['both'])} 题，均未通过 {len(delta['neither'])} 题。",
        f"- 根据不一致的配对做双侧精确符号检验，探索性 p = {delta['p']:.4f}。结果受题量与题目相关性限制。",
        "",
        "|盲测类别|题数|v1|v2|v3|v3 新通过|v3 失去|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]


def score_row(group: str, label: str, row: dict) -> str:
    n = row["total"]
    return (
        f"|{group}|{label}|{row['solved_first']}/{n} · {row['pass1']}%|{row['solved']}/{n} · {row['pass3']}%|"
        f"{row['regressions']}/{n} · {row['regression_rate']}%|{row['proposed']}|{row['avg_attempts']}|"
        f"{row['syntax_rate']}%|{row['token_saving']}%|"
    )


def diagnosis(result: dict, data: dict) -> list[str]:
    lines = []
    for key, title in CATEGORIES.items():
        ids = [
            c["id"] for c in result["cases"] if c["id"] in SPLITS["blind"] and c["category"] == key
        ]
        delta = paired(result, ids)
        solved = [
            sum(result["versions"][v]["runs"][i][FULL]["status"] == "passed" for i in ids)
            for v in VERSIONS
        ]
        lines.append(
            f"|{title}|{len(ids)}|{'|'.join(map(str, solved))}|{len(delta['gained'])}|{len(delta['lost'])}|"
        )
    rates = data["family_rates"]
    lines += [
        "",
        f"将预先划定的 {len(data['families'])} 种机制等权后，v1 为 {rates['v1']}%，v2 为 {rates['v2']}%，v3 为 {rates['v3']}%。"
        "分组在看到题目后、首次求解前完成，属于补充分析。"
        "具体分组与逐组通过数见 [看板数据](../frontend/public/data/v3/diagnostics.json)。",
        "",
        "## 旧 15 题为什么只过 1 题",
        "",
        "v2 首次只将 3 个参考函数排到第一，12 个排到前三，但多轮合计检索到全部 15 个。"
        "真正限制修复的是能否在正确位置生成符合约束的操作，以及有限轮次内能否优先验证它。"
        "唯一成功的 033 能复用已有的并发结果顺序规则。另 14 题按完整流程分为以下三组。",
        "",
    ]
    old = data["by_group"]["extension"]["v2"]
    for kind, count in sorted(old["counts"].items(), key=lambda item: -item[1]):
        if kind != "通过":
            lines.append(
                f"- {kind}，共 {count} 题。{case_ids([i for i, c in old['stages'].items() if c == kind])}。"
            )
    lines += [
        "",
        "例如 028 的根因是两个状态共用了一个键，只翻转大小比较无法保存剩余次数。"
        "034 需要在异步完成时同时检查缓存回写与任务清理的所有权。"
        "032 要保留本轮的订阅快照，040 还要求中途取消立即生效，二者不能套用同一条无条件替换。",
        "",
        "v3 在基线用例上采集生产行覆盖，结合失败帧、静态调用关系和变量生命周期进行定位。"
        "多个 AST 编辑可以组成一次提案。跨轮组合要求上次减少失败、保留全部原有通过项，并且新修改与原锚点不冲突。"
        "所有实际验证都计入最多三次的预算。候选排序不接收题号、参考函数、测试正文、期望值或额外验收。",
        "",
        "|题组|版本|首次第一|首次前三|任一轮命中|曾改参考函数|最终通过|",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for group, title in SIZES.items():
        for v in VERSIONS:
            item = data["by_group"][group][v]
            lines.append(
                f"|{title}|{v}|{item['top1']}|{item['top3']}|{item['any']}|{item['edited']}|{item['counts'].get('通过', 0)}|"
            )
    lines += ["", "### v3 在新盲测中仍未解决的项目", ""]
    blind = data["by_group"]["blind"]["v3"]
    for kind, count in sorted(blind["counts"].items(), key=lambda item: -item[1]):
        if kind != "通过":
            lines.append(
                f"- {kind}，共 {count} 题。{case_ids([i for i, c in blind['stages'].items() if c == kind])}。"
            )
    lines += [
        "",
        "“曾改参考函数”以提案目标计数，包含回滚项。定位排名按函数计算，不能证明命中了出错行。"
        "具体约束、失败改动、补充检查与每轮回放见 [45 题复盘](V3_CASEBOOK.md)。",
        "",
        "### 只改排序能多通过几道题",
        "",
        "先完整重放三轮内的检索和决策，核对与主实验相同，再把实际出现过的其他候选逐个放入新副本执行。"
        "v2 对每轮已生成的候选按补丁去重。v3 每轮取前 64 个基础计划中可渲染的补丁，"
        "并保留正式试过的跨轮组合。表中单位均为去重后的补丁，包含原流程实际试过的项。"
        "此检查在主评测后进行，额外运行不参与主成绩。",
        "",
        "|题组与记录|不同补丁|正式试过|另行检查|收集错误|超时|通过原测试|也通过补充验收|",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
        *[
            f"|[{p['version']} · {SIZES[group]}](../backend/benchmark/experiments/{p['archive']})|"
            f"{p['total']}|{p['tried']}|{p['total'] - p['tried']}|{p['collection']}|{p['timeout']}|"
            f"{p['original']}|{p['accepted']}|"
            for group, p in data["pools"].items()
        ],
        "",
        "**旧 15 题的 52 份未试候选全部失败。** v2 只有 033 的提交顺序修改能通过。"
        "028、029 的 3 份提案虽通过编译，但导致 pytest 无法完成收集。"
        "在这批已经产生的候选里，即使事先知道每个结果，也无法靠重排多通过一题。",
        "",
        "**新 30 题的 172 份未试候选里仅 061 多通过原测试。** "
        "该候选在第一、三轮排第四，将分母从 `length + spacing` 改成 `length - spacing`。"
        "这会把间距当成可用空间，两项独立验收都失败。其余通过的 043、047、056 已在正式流程中通过。"
        "这项检查不能排除改变检索路径、增加新操作或尝试其他组合后获得更好结果。",
    ]
    return lines


def experiments(result: dict, data: dict) -> list[str]:
    metrics = result["split_metrics"]["blind"]
    arms = data["controls"]
    probes = data["variants"]
    lines = [
        "",
        "## 盲测上的三种策略",
        "",
        "|策略|版本|Pass@1|Pass@3|曾回归|提案数|平均提案|语法合法|上下文节省估算|",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
        *[score_row(LABELS[s], v, metrics[v][s]) for v in VERSIONS for s in STRATEGIES],
        "",
        "单文件和单轮 AST 都只有一次提案机会。完整流程同时增加了诊断和重试预算，"
        "不能把它和单轮策略之间的全部差距解释为某一种技术的作用。",
        "",
        "**盲测的单轮 AST 与完整流程通过了完全相同的 043、047、056。** "
        "单轮 AST 用 22 次提案，12 题曾回归。完整流程用 70 次提案，27 题曾回归。"
        "其中 056 在单轮 AST 直接通过，完整流程先提出了一个超时补丁。"
        "只能说重试挽回该流程自己的第一次错误，不能声称重试在这批新题上比单轮多修了问题。"
        "若优先考虑风险和执行成本，这批项目支持先看单轮结果，再由人决定是否继续。",
        "",
        "## 控制变量与输入变体",
        "",
        "组件实验独立执行各组修复并验证。Python 驱动的完整组必须与 LangGraph 逐题决策相符。"
        "每行固定相同题目和预算，列出完整流程通过数。各组件会相互影响，差值不能直接相加。",
        "",
        "|组件对照|首批 25|旧新增 15|新盲测 30|盲测提案|盲测曾回归|全部 70 题中失去的项目|新增|",
        "|---|---:|---:|---:|---:|---:|---|---|",
        *[
            f"|{row['title']}|{row['foundation']}|{row['extension']}|{row['blind']}|"
            f"{row['proposed']}|{row['regressions']}|{case_ids(row['lost'])}|{case_ids(row['gained'])}|"
            for row in arms
        ],
        "",
        "移除静态摘要及换回 v2 候选逻辑，都会失去 043 和 056。前者需要识别可撤销旧索引的反向操作，"
        "后者需要关联创建异步任务的位置与任务完成后的两个写入点。切断调用边只让 031 掉分。"
        "移除行覆盖没有任何题的最终通过状态改变，盲测曾回归的题数反而由 27 降至 17。"
        "当前小样本没有证据表明覆盖排序提高了最终通过率。以上是相同输入下的组件对照，不能外推到任意仓库。",
        "",
        "下表在原 40 个开发项目上重新启动 LangGraph 与 pytest。去除提示时仅保留一条通用修复请求。"
        "改名组还替换文件、顶层函数、顶层类及测试函数名，保留局部变量和方法名。"
        "执行前后反向映射测试名，核对基线用例及通过状态。这 240 次执行仍只对应 40 个项目。",
        "",
        "|输入|首轮通过|三轮内通过|曾回归|",
        "|---|---:|---:|---:|",
        *[
            f"|{row['title']}|{row['first']}|{row['solved']}|{row['regressions']}|"
            for row in probes
        ],
        "",
        "## 成功补丁的第二次验收",
        "",
        "每个项目按最终补丁内容去重。在新副本中加入项目外的测试，先复现原始缺陷，再重放成功补丁。"
        "若未通过原测试或改变收集集合则整项核验报错。补充检查失败仍按原指标记录，并单独列出。",
        "",
        "|题组|所有版本与策略的不同成功补丁|通过补充验收|v3 完整流程通过补充验收|v3 验收用例数|修改前失败|修改后失败|",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, title in {**SIZES, "all": "合计"}.items():
        r = data["acceptance_groups"][name]
        lines.append(
            f"|{title}|{r['unique']}|{r['accepted']}|{r['v3_accepted']}/{r['v3_full']}|"
            f"{r['v3_extra']}|{r['v3_failed_before']}|{r['v3_failed_after']}|"
        )
    rejected = [i for i, r in data["accepted"]["v3"].items() if r["failed"]]
    lines += [
        "",
        f"v3 完整流程的补充验收失败题为 {case_ids(rejected)}。"
        "补充检查扩大了测试覆盖范围，仍不能保证对所有输入都正确。",
        "",
        "## 执行账目与复现",
        "",
        f"主实验启动于 {result['generated_at']}。环境为 "
        + " · ".join(f"{k} {v}" for k, v in result["environment"].items())
        + "。",
        "",
        "|版本|三策略执行|补丁提案|已回滚|pytest 进程|验证超时|完整流程检索|完整流程 pytest|完整流程超时|",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for v, r in result["audit"].items():
        lines.append(
            f"|{v}|{r['runs']}|{r['proposals']}|{r['rollbacks']}|{r['pytest']}|{r['validation_timeouts']}|"
            f"{r['full_searches']}|{r['full_pytest']}|{r['full_timeouts']}|"
        )
    seal = json.loads(SEAL.read_bytes())
    lines += [
        "",
        "首次采集在 v1 的 045 完整流程中断。旧采集器会把错误补丁造成的测试超时也当成基础设施故障，"
        "从而不发布整批结果。改用[独立记录器](../backend/benchmark/recording.py)后，从头运行全部版本。"
        "原始项目复现失败、基线跳过或超时依然中止评测。候选导致的 30 秒超时按原图的失败与回滚记账，"
        "并检查退出码 124、时间、提案序号及回滚状态。未更改受保护的求解器、测试、题目、阈值或预算。"
        "上表仅计算完整正式矩阵，不含首次中断和后续复核。",
        "",
        "主表按 CPython 3.11 归档。3.10–3.14 上 v3 完整流程通过的项目相同。"
        "3.10 的 AST 反解析会在 031、057 的循环目标外保留括号。"
        "3.14 的 v1、v2 在 019、029 或 060 的失败列表或检索上与主记录存在差异。"
        "为保留逐字补丁比对，分别存放 [3.10 记录](../backend/benchmark/experiments/3.10/) 和 "
        "[3.14 记录](../backend/benchmark/experiments/3.14/)，核验时按解释器选择。",
        "",
        f"- [冻结标签]({SOURCE}/tree/v3-solver-freeze)对应提交 `{data['freeze_commit']}`。"
        f"求解器摘要为 `{data['solver_sha256']}`。",
        f"- [封存标签]({SOURCE}/tree/v3-blind-seal)于 {seal['registered_at']} 登记盲测清单。"
        f"题库、验收与标注摘要为 `{data['blind_sha256']}`。",
        f"- 70 个项目的生产代码、原测试和题面摘要为 `{data['source_sha256']}`。",
        "",
        "在仓库根目录使用已安装依赖的 Python 3.11 执行下列只读核验。主实验逐个重跑 630 次，"
        "检查所有补丁、基线、策略指标、定位排名和回滚。计时及平台相关的报错文本不作字节比较。",
        "",
        "```bash",
        "python -m backend.benchmark.register_blind --workers 4",
        "python -m backend.benchmark.run_swe_eval --check --workers 4",
        "python -m backend.benchmark.v3_acceptance --check --workers 4",
        "python -m backend.benchmark.v3_controls --check --workers 4",
        "python -m backend.benchmark.robustness --check --workers 4",
        "python -m backend.benchmark.candidate_audit --check --workers 4",
        "python -m backend.benchmark.candidate_audit --blind --check --workers 4",
        "python -m backend.benchmark.model_report --check",
        "python -m backend.benchmark.v3_report --check",
        "```",
        "",
        "只看最新版本可用 `python -m backend.benchmark.run_swe_eval --version v3 --check`。"
        "生成独立副本可用 `--output .local/reproduction` 替换 `--check`。"
        "旧版两版本 40 题实验使用 `--version both --check`。",
        "",
        "[主实验](../backend/benchmark/experiments/v3.json) · "
        "[验收明细](../backend/benchmark/experiments/acceptance.json) · "
        "[组件消融](../backend/benchmark/experiments/controls.json) · "
        "[输入变体](../backend/benchmark/experiments/robustness.json) · "
        "[210 条完整回放](../frontend/public/data/v3/)",
        "",
    ]
    return lines


def artifacts() -> dict[Path, str]:
    result, locations, data = assemble()
    data["model"] = model_data()
    data["pools"] = candidate_data(result)
    data["transfer"] = transfer_data()
    data["harness"] = supplement()
    lines = primary(result, data) + diagnosis(result, data) + experiments(result, data)
    lines += [
        "",
        "## 另行运行的本机模型实验",
        "",
        "在主结果已知后，使用同一批 30 题测试 Qwen2.5-Coder 7B 的三种输出方式。"
        "直接 Diff、完整函数与结构化函数体各发出 90 次请求，分别有 3、1、26 次通过应用与编译。"
        "三种方式均为 0/30，所有已应用提案都已回滚。该结果只适用于此次权重、提示、检索与预算。"
        "详见[每题执行记录与模型用量](LOCAL_MODEL_RESULTS.md)。",
        "",
        "另在 [QuixBugs 的 22 个公开程序](TRANSFER_RESULTS.md)上，v2、v3、同一结构化模型分别通过 "
        "3、2、10 题。模型通过的 10 题中有 1 题未通过额外检查。"
        "公开程序可能被模型见过，独立列出，不能抬高自建盲测分数。",
        "",
    ]
    return {
        REPORT: "\n".join(lines),
        MODEL_REPORT: document(data["model"], data["harness"]),
        TRANSFER_REPORT: public_document(data["transfer"], data["harness"]),
        CASEBOOK: casebook(result, locations, data),
        DASHBOARD: json.dumps(data, ensure_ascii=False, separators=(",", ":")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for path, text in artifacts().items():
        if args.check:
            if path.read_text(encoding="utf-8") != text:
                raise RuntimeError(f"Stale evidence: {path.name}")
        else:
            write(path, text)
        print(path.relative_to(PROJECT))


if __name__ == "__main__":
    main()
