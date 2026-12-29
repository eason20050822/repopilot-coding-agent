# Protocol v4 · 小模型行级修复实验预注册

> **先冻结协议，再请求模型。** 本文随 `v4-harness-protocol` 标签固定。成绩另存于[本机结果](LOCAL_MODEL_RESULTS.md)和[迁移结果](TRANSFER_RESULTS.md)。两批题目此前均已公布，v4 是在原盲测集和公开子集上的探索性复测。首次盲测仍以 [v3 主报告](V3_REPORT.md) 为准。

## 从 0/30 出发

[诊断脚本](../backend/benchmark/v4_history.py)校验两个旧档的逐字节摘要，再把每份原答送回当时的转换器，重现被折叠的首个异常。结构化函数体的 90 次回答有 26 次编译成功。另 64 次的首个障碍如下。

| 原标签 | 可复现的首个障碍 | 第 1 / 2 / 3 轮 | 合计 |
|---|---|---:|---:|
| `invalid` | 函数体又包了一层同名定义 | 13 / 21 / 21 | 55 |
| `syntax` | 字符串字面量未闭合 | 2 / 2 / 2 | 6 |
| `unchanged` | 转换前后 AST 相同 | 2 / 0 / 1 | 3 |

55 次 `invalid` 全部触发同一条检查。表中后三列按首个阻断点归因。一份回答可能还有其他错误。26 次可编译提案中 15 次引入回归，16 个项目至少进入一次测试，全部仍有失败。60 次重试的上轮反馈中，40 次含 `INVALID_BODY_RESPONSE`，7 次含字面串 `assert `，仅 2 次超过 900 字符。仅凭长度不能判定信息被淹没。以上均可用 `python -m backend.benchmark.v4_history` 重算。

**预先关心的结果**是全部项目中有多少同时通过原测试与独立补充验收。中间指标用于定位损失发生在哪一步。允许结果为零。单函数限制、定位、格式与失败反馈可能共同起作用。v4 同时改变上下文、解码、编辑和反馈，不能据此估计单项贡献。

## 证据边界

| 组别 | 冻结输入 | 执行方式 |
|---|---|---|
| `projects` | 041–070 全部 30 个，沿用 [v3 语料封印](../backend/benchmark/blind_manifest.json) | CPython 3.11，原项目 pytest，胜出补丁用 `v3_acceptance.verify` |
| `quixbugs` | [原迁移协议](TRANSFER_PROTOCOL.md)的 22 个程序，78 份输入，168 项测试，沿用上游 2 项跳过 | CPython 3.12，原有每用例一百万生产行事件上限，胜出补丁接受独立性质检查 |

- 求解器摘要 `a58b91af9cded8ab8ca961d477339c85c4097b312d734f6d4ab59979efdd2b77`，盲测语料摘要 `a04681af670ea19728e601396374eb4ae646758650c2f0b57d76389a038cfd3e`。v3 的 Python 文件清单、求解器、检索、回放和首次结论保持原样。
- [协议引擎](../backend/engine/v4/protocol.mjs)由 Node.js 批量构造消息和逐项目 JSON Schema。[Python 适配层](../backend/harness_v4/protocol.py)只传入当前需求、按相对路径排序的生产代码、原测试运行诊断和本项目之前的失败记录。小仓完整展示，上限 12,000 字符、240 行。超界则停止实验，不丢题。旧三组沿用原检索片段，输入与 v4 有差异。
- 编排器按键管理名单、文件校验与计分。模型和编辑器均不接收题号、参考位置、参考补丁、测试文件正文、跨项目记忆或追加验收结果。原 pytest 打印的失败表达式、用例名、实参与取值可以进入提示。QuixBugs 说明来自故障程序自身，公开代码可能曾出现在训练数据中。
- 两个历史模型档的原始字节和 v4 引擎、执行器、输入校验及评分规则一起由[封印程序](../backend/benchmark/v4_lock.py)核对。推理前后比对标签中的清单与工作树。若不一致则终止。离线查档无需本机模型或 Git 标签。

## 从一份回答到一次判定

1. **行级协议。** 每个文件展示 `全局行号|源码`。只允许函数体内非空行作为端点。返回一条变更说明和一至两段闭区间，支持不同函数或文件。每段限原始 1–24 行、新增 0–24 行，禁止跨函数或重叠。行号始终相对于初始版本。以下为数据形状示意，不进入模型提示。

   ```json
   {"change":"Use the supplied factor","edits":[{"start":8,"end":8,"new_lines":["return value * factor"]}]}
   ```

2. **确定性清洗。** [转换器](../backend/harness_v4/edits.py)按原快照找出真实 `old_lines`。识别完整围栏、行标签、嵌入换行与误带的单个同名同签名 `def` 头，保留相对缩进，将首行对齐原语句。若编译仅报缩进错误，对明确的两行块尝试一次子句缩进。没有模糊匹配、语义补写、额外抽样或手改。将各段逆序合成一个 Unified Diff，两处须同时成立。
3. **本地预检。** 编译完整文件，检查 AST、函数签名、模块结构、导入白名单、静态未定义全局名和敏感操作。拒绝无执行变化、非法结构与不受支持的导入。只查受信标准库，不载入候选代码。预检在启动 pytest 前完成，无法证明运行时正确性。拒绝同样耗一轮模型预算。
4. **按摘要审阅。** 由本次执行者 Codex 对每份可应用候选逐份查看风险，以完整 SHA‑256 记录 `approved` 或 `denied`。不得因判断可能得低分而拒绝、改稿、挑选或重抽。拒绝计失败。只在可信来源的临时副本上运行，工作区复制、静态检查及超时无法提供操作系统级隔离。
5. **测试与回滚。** 每次从全新副本开始，复核快照和补丁摘要，精确应用，重新编译实际文件，再运行原 pytest，限时 30 秒。只在退出码为零、原活动用例全部通过、无额外失败且上游跳过列表不变时成功。任一步失败都不保留已应用改动，回滚后核对快照。首次成功立即停止。
6. **压缩反馈。** [反馈器](../backend/harness_v4/feedback.py)提取至多三条失败，保留断言、比较值、绑定或报错。初次诊断不超过 1,200 字符。重试明确从原版开始，优先报告新回归、已经修好的断言、预检或回滚原因，并附此前所改行段。每轮历史限状态 800 字符及编辑 420 字符，中间一个换行。连续重复仍计入预算。
7. **隔离验收。** 两个组的所有推理和原测试结束后才运行追加验收。先在原始程序验证补充检查能暴露原错，再对原测试胜出的同一份补丁执行合并套件。自建项目使用已封存的全部附加断言。QuixBugs 沿用 12 组[旧性质](../backend/benchmark/transfer_checks.py)，另为其余 10 个程序预先补齐[独立性质](../backend/benchmark/v4_properties.py)。不读取上游参考实现，额外失败不再重试。

## 运行预算与计分

- 沿用[首两组](LOOPBACK_PROTOCOL.md)的 Qwen2.5-Coder 7B Instruct Q4_K_M，GGUF SHA‑256 为 `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`。Windows Vulkan llama.cpp b13731 的 `llama-server.exe` 摘要为 `92b90e0cb66455502177d22ca9857c287c92a93a3e2755f0289796087297d7b8`。
- [临时服务](../backend/harness_v4/local.py)仅在 `127.0.0.1` 随机端口运行。每批随机密钥，禁用 UI、工具和提示缓存，Vulkan0，99 层卸载，Flash Attention 开，4 线程，单并发，种子 0，温度 0，8,192 上下文，每次最多生成 2,048 token。请求前核对二进制与权重，批次结束关闭子进程并删除密钥。设备差异可能改变输出。
- 每项目至多三次调用，按轮次顺序运行。返回空串、截断、预检拒绝、安全拒绝、超时和重复提案都占一次。每次先写占位，再存完整回执。已保存回执可离线续评，缺回执的已占位请求必须停查，不自动重试。基础设施故障单列，不隐形替换。三轮包含上轮反馈，不能当作三个独立样本。
- **回答分母**为实际收到的全部回答数。有效输出统一指确实成功应用的补丁，编译通过指应用后通过编译。同列另报 v4 解码数和通过预检数。**项目分母**固定为 30 或 22。进入测试指至少一份候选执行过原 pytest，排除基线。分报首轮成功、三轮内原测试成功、补充验收成功和实际补验覆盖数。两组、各协议不合并计分。
- [归档核验](../backend/benchmark/v4_verify.py)从原请求、服务 JSON 响应、原答、清洗标记、编辑前后行、补丁、审批、计时、用量和 pytest 记录重建每轮。保留每次推理起点、请求往返毫秒、执行诊断和结束时间。推理耗时不含载入、审阅及测试。归档不含 Authorization、个人路径或临时密钥。离线重算验证记录自洽性，不能证明每条日志的物理来源。

## 独立复现

在可信 Windows 环境安装 Node.js 22.12+，为 CPython 3.11、3.12 分别安装 `requirements.txt`。取回 `v4-harness-protocol` 标签，校验已提交清单，勿重新生成。按[原约定](LOOPBACK_PROTOCOL.md)准备同一 GGUF 和 Vulkan 构建，放入 `.local/v4/runtime/` 及其 `bin/`。按[迁移协议](TRANSFER_PROTOCOL.md)把固定的 QuixBugs 源放到 `.local/v3/public-source/`，也可给每条实验命令传同一个 `--source`。每次复现用新的空 `--work` 目录。

```powershell
$P = ".venv/Scripts/python.exe"
$Q = ".local/v4/py312/Scripts/python.exe"
$Module = "backend.benchmark.v4_harness"
& $P -m backend.benchmark.v4_history
& $P -m $Module baseline --group projects
& $Q -m $Module baseline --group quixbugs
```

以下以首轮自建项目为例。`infer` 后检查 `.local/v4/study/projects/wave-1/` 的每份 `*.patch`，在同目录保存 UTF‑8 的 `decisions.json`，内容为补丁摘要到审核结论的 JSON 对象。每轮先审核再执行 `evaluate`。对 `--wave 2`、`--wave 3` 重复，再用 `$Q` 与 `--group quixbugs` 顺序执行三轮。已通过的项目自动退出。

```powershell
& $P -m $Module infer --group projects --wave 1
# 按文件内容与完整摘要逐份审阅，写入 decisions.json
& $P -m $Module evaluate --group projects --wave 1
```

两个组均结束后，以下命令在本地生成新的 `.local/v4/v4_harness.json`。发布记录另存为 `backend/benchmark/experiments/v4_harness.json`，归档命令拒绝覆盖已有文件。

```powershell
& $P -m $Module accept --group projects
& $Q -m $Module accept --group quixbugs
& $P -m $Module archive
```
