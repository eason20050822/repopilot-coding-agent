# RepoPilot-Agent 文档导航

[项目首页](../README.md) · [在线修复工作台](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3) · [离线单文件](https://eason20050822.github.io/repopilot-coding-agent/RepoPilot.html) · [三天源码练习](STUDY_PLAN_3DAYS.md)

## 面试官 3 分钟必看

沿着一轮修复看审批和回滚，再对照成功与失败记录，检查每个项目是怎样计分的。

| 时间 | 打开这里 | 看完能回答什么 |
| --- | --- | --- |
| 前 45 秒 | [架构图 · LangGraph 的分支](ARCHITECTURE_AND_WALKTHROUGH.md#状态图的分支) | 人工拒绝后走哪条边？验证失败后，哪份副本会回滚？ |
| 接下来 75 秒 | [评测总览](V3_REPORT.md) · [交互看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval) | 为何开发集能修好 40/40，冻结后新题只修好 3/30？原先通过的测试有没有被破坏？ |
| 最后 60 秒 | [面试手册 · 现场演示](INTERVIEW_PLAYBOOK.md#三分钟现场演示) | 对照 [034 的两轮修复](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3) 和 [054 的部分修复](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=054)，解释为什么后者必须撤销。 |

准备大模型面试，可直接看[四协议漏斗](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4)和[45 秒口述稿](INTERVIEW_PLAYBOOK.md#harness-v4)。现场演示如何发现「原失败项全绿，旧测试却被改坏」的补丁。

第一次读 Python 项目，建议从[寒假三天学习手册](STUDY_PLAN_3DAYS.md)开始。只需跟读 6 个源码文件，在临时副本里完成 4 次单行修改。准备面试时再选一套[简历写法](INTERVIEW_PLAYBOOK.md#四套简历写法)，用[追问与现场回答](INTERVIEW_PLAYBOOK.md#追问与现场回答)自测。

## 深度实验归档

### 确定性修复引擎

| 要查的问题 | 证据 |
| --- | --- |
| 如何防止根据盲测结果调参或删题？ | [V3_PROTOCOL · 冻结协议](V3_PROTOCOL.md) 记录预算和计分规则。先[冻结引擎](https://github.com/eason20050822/repopilot-coding-agent/tree/v3-solver-freeze)，再[封存 30 题](https://github.com/eason20050822/repopilot-coding-agent/tree/v3-blind-seal)。 |
| 为什么 30 个项目未必提供 30 个独立样本？ | [V3_FAMILIES · 相近机制](V3_FAMILIES.md) 给出 21 组划分与等权复算方法。 |
| v2 新增 15 题只通过 1 题，问题出在哪？ | [V3_CASEBOOK · 旧 15 题](V3_CASEBOOK.md#旧新增) 和[冻结后 30 题](V3_CASEBOOK.md#冻结后盲测)逐题列出约束、候选、回归与验收。 |
| 扩大候选池或移除行覆盖会怎样？ | [候选复核](V3_REPORT.md#只改排序能多通过几道题) · [消融与改名实验](V3_REPORT.md#控制变量与输入变体) · [成功补丁二次验收](V3_REPORT.md#成功补丁的第二次验收) |
| 如何复查旧版成绩？ | [SWE_BENCH_REPORT · v1/v2 历史记录](SWE_BENCH_REPORT.md)保留当时的 40 题口径。这些自建题后来都用于 v3 开发。 |

### 本机模型与跨来源迁移

下列实验分别计分。模型实验复用了已经揭晓结果的项目，公开算法题也可能出现在预训练资料中。

| 实验 | 先读结果 | 再查协议 |
| --- | --- | --- |
| 本机 Qwen2.5-Coder 7B | [360 次回答与逐题复盘](LOCAL_MODEL_RESULTS.md) · [四协议漏斗](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4)。v4 可编译 34/90，盲测集复测仍为 0/30。 | [直接 Diff 与完整函数](LOOPBACK_PROTOCOL.md) · [结构化函数体](STRUCTURED_PROTOCOL.md) · [v4 行级编辑](V4_HARNESS_PROTOCOL.md) |
| v4 失败诊断 | [为什么 55 次 invalid 都是包装错误](LOCAL_MODEL_RESULTS.md#旧协议何处丢失了回答) · [缩进清洗的反例](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4&case=064) · [复验相同补丁](LOCAL_MODEL_RESULTS.md#用真实-pytest-再跑相同补丁) | [冻结提交](https://github.com/eason20050822/repopilot-coding-agent/commit/48621abe87d5257bae6060b6015f16810ff261a9) · [完整回执](../backend/benchmark/experiments/v4_harness.json) |
| 跨源 QuixBugs | [22 个公开项目逐项结果](TRANSFER_RESULTS.md) · [两组模型对照](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs)。函数体原测 10/22、补验 9/22，v4 原测与补验均为 4/22。 | [上游版本、选题与验收](TRANSFER_PROTOCOL.md) · [`wrap` 反例](TRANSFER_RESULTS.md#原测试不足以排除不收敛) |

## 复现与查账

- **本机上手**　[安装与启动](../README.md#quickstart) → [接入可信项目](ARCHITECTURE_AND_WALKTHROUGH.md#project-tests) → [自己运行评测](../README.md#reproduce)。
- **只核对证据**　[原始记录](../backend/benchmark/experiments/) → [执行账目与复现](V3_REPORT.md#执行账目与复现) → [看板读取的公开数据](../frontend/public/data/v3/)。
- **复查 CI**　[工作流](../.github/workflows/deploy-pages.yml)列出各 Python 版本实际重跑的实验，以及前端测试和 Pages 发布条件。
