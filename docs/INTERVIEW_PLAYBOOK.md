# RepoPilot-Agent 面试手册

**讲一个改错两次、第三次才修好的问题。** 面试官可以直接核对补丁、测试名和每次回滚。第一次准备项目介绍时，先练下面的开场，再做 Q04 的现场演示，最后用 Q19–Q23 回答评测追问。

## 30 秒开场

> 我做了一个能在本地复现 Python 缺陷、生成小补丁并重新跑测试的代码修复智能体。最有意思的是一道站台换班题。程序应该在 12 点 20 分只显示下一班车，前两次修改却分别破坏了时段校验和首分钟显示。我的流程能找出新失败的测试，撤销改动，换一个候选继续验证。第三次才改对结束时刻的判断。整个过程有 LangGraph 节点记录、补丁和真实的 pytest 输出，离线也能演示。

## 三套简历写法

每套都按 STAR 顺序交代遇到的问题、目标、采取的行动和可复查的结果。根据岗位挑一套，保留你能现场解释的部分。下面的数字固定引用 **v1 首批 25 题**，扩容后的对照数据见[当前评测报告](SWE_BENCH_REPORT.md)。

### A · Coding Agent 与算法工程

- 针对跨文件缺陷定位困难、单次补丁易误改的问题，使用 Python AST 构建符号与调用图，结合 BM25 检索、LangGraph 条件路由与 pytest 失败反馈实现最多三轮修复。在 25 个自建 Python 项目上，v1 完整流程通过 11 题，较单轮 AST 多通过 8 题，累计通过率从 12% 提升到 44%。

### B · 智能体工具与后端工程

- 为让代码工具可被外部客户端复用并控制写入范围，基于 FastMCP 发布 6 个带输入输出约束的工具，支持 stdio 与 Streamable HTTP。通过临时副本、修订号校验和精确 Diff 回滚保护源文件。在 001 号运费项目的 HTTP 集成测试中，将 5 项通过、2 项失败修至 7 项全过，并拦截旧版本请求。

### C · 评测与可观测性

- 为复盘智能体在哪一轮引入回归，搭建 5 类、25 个独立微型项目的三策略对照实验，使用 FastAPI SSE、SQLite 和 React 展示逐轮补丁与测试记录。在 v1 的 75 次策略运行中，完整组生成 64 份候选补丁，识别并回滚 53 次未通过的改动，其中 45 次丢失了原本通过的测试。

### 数字从哪里来

[首批报告](https://github.com/eason20050822/repopilot-coding-agent/blob/52984f1a56fb694785b51088a54746b04577ffb3/docs/SWE_BENCH_REPORT.md)和[原始记录](https://github.com/eason20050822/repopilot-coding-agent/blob/52984f1a56fb694785b51088a54746b04577ffb3/backend/benchmark/results.json)锁定同一提交 `52984f1`。该批使用本地确定性引擎，25 个独立项目共收集 153 个 pytest 测试项，原始状态为 103 个通过、50 个失败。**项目数、测试项数和补丁数是三个不同的分母。**

| v1 策略 | 首轮通过项目 | 三轮内通过项目 | 生成补丁 | 曾出现回归的项目 |
| --- | ---: | ---: | ---: | ---: |
| Baseline-SingleFile | 1/25 | 1/25 | 23 | 19/25 |
| SingleShot-AST | 3/25 | 3/25 | 25 | 20/25 |
| RepoPilot-Full | 3/25 | 11/25 | 64 | 22/25 |

这是参考 SWE-bench 任务形式自建的定向回归集。它能说明这些项目上的行为，不能用作官方 SWE-bench 成绩，也没有测出某个商业模型的修复率。

## 25 道追问与现场回答

### 一、状态图与失败恢复

#### Q01 · 这个智能体的自主决策体现在哪里？

我给它一段问题描述和一个可信仓库。程序先用原始测试确认问题存在，再决定检查哪些符号、尝试哪个补丁。每次验证都会产生新证据。程序可以据此结束、撤销后重试，或在缺少可靠候选时停止。流程骨架由我预先定义，本地模式的决策空间受修复规则限制。

**现场证据**　打开 [`STEPS` 和 `_route`](../backend/graph/runner.py)，沿 `APPLY_AND_VERIFY` 分别走一次通过和失败路径。解释无须修复时如何提前进入报告节点。

#### Q02 · 为什么使用 LangGraph？状态里具体装了什么？

这个任务会回到先前的定位阶段。显式的图能把这种循环、每一步的输入和停止条件放到一起检查。`State` 保存索引、基线、上下文、历次尝试、最近的测试结果和终态。节点只返回变化的字段。临时目录、事件回调和人工审批函数放在本次运行的 `Runtime` 中，避免把运行资源混进对外报告。

**现场证据**　对照 [`State` 与 `Runtime`](../backend/graph/nodes.py)、[Pydantic 请求及报告类型](../backend/graph/types.py) 和 [`StateGraph` 的构建代码](../backend/graph/runner.py)。图状态里仍有内存对象，不能据此声称支持任意节点断电续跑。

#### Q03 · 如果缺少 LangGraph，或者运行到一半出错，会发生什么？

自动模式在导入 LangGraph 失败时可以转用 Python 驱动器。明确指定 `langgraph` 时，依赖缺失会暴露出来。两套驱动器共享节点和路由表，我用同一题比较节点顺序、审批记录和补丁内容。已经执行中的节点若发生异常，不会偷偷从头再跑一次，避免重复模型请求或副作用。

**现场证据**　运行 [两套执行器的一致性测试](../tests/test_graph.py)，再指向同文件的 `test_no_second_run_after_a_node_exception`。

```powershell
python -m pytest -q tests/test_graph.py -k "real_drivers or automatic_fallback or no_second_run"
```

#### Q04 · 能不能展示一次真实的自愈，讲清两次错误？

021 号站台项目要求时段左闭右开。G3 的展示区间是 `[12:10, 12:20)`，G5 是 `[12:20, 12:35)`。交接瞬间只能显示 G5。原始 7 项测试中，5 项通过，2 项失败。v1 在同一份原始代码上依次试了三种补丁。

| 轮次 | 修改位置 | 验证结果与下一步 |
| --- | --- | --- |
| 1 | `Slot.__post_init__` 把 `start >= end` 改为 `start > end` | 零时长时段变得合法，`test_invalid_slot` 新失败，回滚 |
| 2 | `Slot.visible` 把 `instant < start` 改为 `instant <= start` | 发车展示首分钟被误排除，`test_visible_from_first_minute` 新失败，回滚 |
| 3 | `Slot.visible` 把 `instant > end` 改为 `instant >= end` | 到结束时刻就隐藏车辆，7 项全过，保留最后的 Diff |

**现场证据**　先展示[原始时段判断](../backend/benchmark/repos/021_platform_board/platform_slots.py)和[站台测试](../backend/benchmark/repos/021_platform_board/test_board.py)。在仓库根目录使用已装依赖的 Python 运行以下代码，显式选择 v1。比较新旧实现时，以[首批第 021 题的逐条记录](https://github.com/eason20050822/repopilot-coding-agent/blob/52984f1a56fb694785b51088a54746b04577ffb3/frontend/public/data/runs/021.json)核对三次改动。

```python
from backend.graph.runner import run_repair
from backend.graph.types import RunRequest

request = RunRequest(case_id="021", version="v1", engine="local", runner="langgraph")
report = run_repair(request)
for a in report.attempts:
    print(a.number, a.target, a.passed, a.rolled_back, a.regressions)
print(report.diff)
```

#### Q05 · 人工审批如何防止重复点击、错批下一轮和无限等待？

HITL 指在自动流程中保留人的决策点。我把待审补丁与任务 ID、尝试轮次绑定。工作线程在条件变量上等待，接口只接收当前轮的首次有效决定。过期或重复审批返回 HTTP 409。默认等待上限是 600 秒，超时不会应用补丁。等待会占用一个工作线程，因此并发容量是真实约束。

**现场证据**　从 [`Service.respond`](../backend/service.py) 看轮次判断和互斥，再看[审批超时与并发竞争测试](../tests/test_service.py)。服务重启后，旧任务会被标记为中断，SQLite 保留审批和事件记录，临时工作区无法从日志自动重建。

### 二、代码定位与模型选择

#### Q06 · AST 索引怎么跨文件找到出错的函数？

AST 是抽象语法树。索引器先把每个 Python 文件解析成语法树，记录类、函数、签名、行号和作用域中的名字绑定，再把导入别名与调用位置连到仓库里的定义。图上每条调用边都能指回源码行。比如 001 号题的入口是运单预订，重量上限却由另一个文件的 `Offer.accepts` 判断。

**现场证据**　打开 [`Module` 和 `link`](../backend/indexer/analysis.py)、[符号索引](../backend/indexer/index.py)以及[运费判断](../backend/benchmark/repos/001_freight_fit/tariffs.py)。静态解析不会导入目标模块。运行时替换的方法、动态属性访问和星号导入都可能导致漏边，调用图不能当作完整执行轨迹。

#### Q07 · BM25、符号精确命中和一跳扩展分别解决什么问题？

BM25 负责按词项相关度排序。只在少数函数出现的词更有辨识度，词频收益逐渐饱和，长度归一化可以降低大函数的天然优势。v1 把文件路径、限定名和局部源码拼成检索文档，完整符号名命中额外加 8 分。调用者和被调用者可以获得相邻节点原始分数的 30%，多个邻居取最大值。只传一跳，避免公共工具函数把分数继续扩散。

**现场证据**　[`_bm25` 与 `rank`](../backend/indexer/ranking.py) 的 v1 参数是 `k1=1.5`、`b=0.75`。用 [`test_exact_symbol_match_and_one_hop_only`](../tests/test_indexer.py) 解释为什么两跳外的函数不会反复收到同一条线索。

#### Q08 · Repo Map 能节省多少上下文？怎么测量？

Repo Map 是文件、符号和依赖关系的简明目录。v1 在常规检索路径中最多选 3 个生产代码片段，把相关符号名和片段交给补丁生成器。每题计算 `1 - 最后一轮入选上下文估算量 / 全部生产代码估算量`，再对题目求均值。首批完整组节省 24.81%。单文件组节省 49.41%，却只修好 1 题，说明压缩率必须结合修复率看。

**现场证据**　[`estimate_tokens` 与 `select_context`](../backend/engine/context.py) 按最长 8 个字符的字母数字串、下划线及其他非空白字符近似计数。指标不含问题描述、历史反馈和各轮累计开销。谈到费用时，要另取具体模型的分词器和服务端用量。

#### Q09 · 没有模型密钥还能修代码，是否给每道题写了答案？

本地引擎把排序后的生产代码片段再解析成 AST，按表达式类型生成候选，例如改变边界比较、修正除法取整、区分零值和缺失值。v1 用规则分数减去片段名次惩罚，跳过已经试过的 Diff。它可以处理同类新项目，也可能因为缺少合适规则而无解。023 号题就留下了可复查的失败记录。

**现场证据**　看[规则枚举](../backend/engine/operators.py)、[候选排序与局部替换](../backend/engine/local.py)和[题库外的影院票额测试](../tests/test_graph.py)。`_splice` 按 UTF-8 字节偏移定位修改范围，避免源码中有中文时切错字符。题库外单例能验证接口可迁移，对泛化能力的估计仍需要独立样本。

#### Q10 · 如何接入兼容的远程模型？请求失败会不会污染结果？

服务端从环境变量读取端点、模型名和密钥。远程模式向 `/chat/completions` 发送问题、选中的片段和有限的上轮反馈，要求返回最小 Unified Diff。响应还要经过同一条审批、补丁校验、编译和测试路径。远程调用失败会明确报告错误，避免把本地规则结果记在远程模型名下。

**现场证据**　看[端点检查](../backend/config.py)、[HTTP 适配器](../backend/engine/remote.py)和[协议测试](../tests/test_models.py)。测试用 `httpx.MockTransport` 验证请求格式、错误脱敏和响应解析。首批基准没有调用真实厂商，不能据此承诺某个厂商的可用性、成本或时延。远程模式会发送代码和失败摘要，运行前需要确认项目允许外发。

### 三、MCP 工具与工作区

#### Q11 · LangGraph 和 MCP 是什么关系？图内每一步都走网络吗？

LangGraph 决定先运行哪个节点，以及失败后回到哪里。MCP 是模型上下文协议，负责把工具及参数约束暴露给其他客户端。仓库内的图节点直接复用索引、Diff 和测试模块。MCP 服务也封装这些模块，拥有自己的临时副本。因此外部调用工具不会修改正在审批的修复任务。

**现场证据**　把[图节点的导入与调用](../backend/graph/nodes.py)和[MCP 工具注册](../backend/mcp_server/registry.py)并排展示。两条入口复用底层实现，各自维护状态。

#### Q12 · 怎么证明使用了标准 MCP？六个工具分别做什么？

我用官方 Python SDK 的 FastMCP 注册工具，提供 stdio 和挂载在 `/mcp/` 的 Streamable HTTP。HTTP 集成测试先完成初始化与能力协商，再通过 `tools/list` 读取定义、通过 `tools/call` 调用，最后检验结构化结果。工具的输入输出都有模式约束。

| 工具 | 演示动作 |
| --- | --- |
| `get_repo_map` | 查 001 号项目的文件和符号目录 |
| `read_code_slice` | 读取 `tariffs.py` 第 11–14 行 |
| `search_symbol_refs` | 查找 `book_freight` 的定义和引用 |
| `apply_unified_diff` | 在临时副本中修改重量上限比较，校验编译结果 |
| `run_pytest_sandbox` | 对指定修订版运行 pytest，比较修复前后的测试 ID |
| `git_diff_summary` | 与初始快照比较增删行数，查看修改了哪些路径 |

**现场证据**　执行[HTTP 协商与 stdio SDK 测试](../tests/test_mcp.py)，再指向[输出模型](../backend/mcp_server/schema.py)。`git_diff_summary` 直接比较快照内容，不依赖副本里存在 `.git`。

```powershell
python -m pytest -q tests/test_mcp.py -k "http_negotiation or stdio_sdk"
```

#### Q13 · 多个客户端同时打补丁，怎样避免覆盖彼此的结果？

每个服务实例有一份临时副本。一次成功修改让 `revision` 加一。调用方可以携带 `expected_revision`，让服务拒绝依据旧快照生成的补丁或对旧版本的测试请求。操作还会尝试取得互斥锁，占用时立即返回忙碌。版本检查管过期输入，锁管同时进入临界区。

**现场证据**　看 [`Scratch.execute` 与 `check_revision`](../backend/mcp_server/session.py)。这个参数是可选的，客户端需要主动携带。HTTP 传输配置为无状态，同一服务实例里的工作区仍然共享。要做多租户，需要独立分配工作区并加入身份和权限检查。

### 四、补丁可靠性与测试隔离

#### Q14 · Diff 的行号已经过期，为什么还能精确应用？

Unified Diff 的每个修改块都带旧内容和上下文。我会检查新旧行数、路径和修改顺序，然后把上下文行与被删除的原始行一起作为匹配条件。文件上方多了一行注释时，只要原文仍唯一匹配就能重新定位。找不到、匹配多次、块重叠或整文件替换都会拒绝。行号相同也不能消除重复文本的歧义。

**现场证据**　读 [`_hunk` 与 `_rewrite`](../backend/sandbox/patch.py)，对照[行号漂移和重复上下文测试](../tests/test_patch.py)。这套校验能发现不可靠的应用位置，业务含义还需靠测试验证。

#### Q15 · 多文件修改到一半失败，还能撤回吗？

写入前会先检查所有目标文件和修改块。每个文件都通过同目录临时文件和 `os.replace` 写回。若后续文件写入出错，程序按相反顺序恢复已写入的文件。正常应用后会返回 `Receipt`，测试失败时依据它撤销修改。回滚前还会核对当前字节，防止覆盖别人的新改动。

**现场证据**　看 [`_commit` 和 `Receipt.rollback`](../backend/sandbox/patch.py)，以及[模拟第二次写入失败的测试](../tests/test_patch.py)。这里的原子性只覆盖单文件替换，多文件依靠补偿恢复。进程突然退出时应丢弃该临时副本，重新从原仓库构建。

#### Q16 · 临时副本能够保证代码安全吗？

它主要防止误写原仓库。修复任务使用一个可修改的副本，每次 pytest 再创建一次性副本。复制阶段会排除部分敏感目录和配置，拒绝链接、特殊文件及超额快照。补丁只允许指定范围内的既有 Python 源文件。测试进程使用精简环境，并通过 Python 审计钩子限制常见越界写入、子进程和网络操作。

**现场证据**　对照[快照策略](../backend/sandbox/workspace.py)、[审计钩子](../backend/sandbox/_worker.py)和[隔离测试](../tests/test_sandbox.py)。当前只面向可信项目。任意文件读取、原生扩展和资源耗尽都需要额外的系统级隔离。面对未知代码，我会使用独立虚拟机或受限容器，并配置文件挂载、网络和资源配额。

#### Q17 · 单测死循环或疯狂打印日志怎么办？

执行器通过固定参数启动 Python 工作进程，后台线程持续读取输出，避免子进程被写满的管道卡住。日志保留有上限的尾部内容。超过时限后，Windows 使用 `taskkill /T /F`，Unix 使用独立进程组终止子进程，测试结果会带 `timed_out` 标志和返回码 124。基准脚本遇到测试超时会中止本次评测，避免把机器异常当作算法失败。

**现场证据**　看[进程、日志与超时处理](../backend/sandbox/runner.py)和[评测入口](../backend/benchmark/run_swe_eval.py)。现场只需执行已有的两项隔离测试。

```powershell
python -m pytest -q tests/test_sandbox.py -k "infinite_loop or log_cap"
```

#### Q18 · 测试全绿是否足以判定修好了？怎么防止少跑用例？

我记录基线每个 pytest 测试项的唯一标识，也叫 node ID。通过判定要求进程正常退出、没有失败和超时、有实际通过项，原有通过项全部保留，原先失败的具体测试项也要转为通过。原来通过的项若消失或被跳过，同样会记为回归。编译检查只能验证语法，测试覆盖范围之外的逻辑仍有风险。

**现场证据**　看 [`apply_and_verify`](../backend/graph/nodes.py)、[`Results` 的测试报告钩子](../backend/sandbox/_worker.py)和[跳过测试仍不能通过的用例](../tests/test_graph.py)。结果来自结构化测试报告，终端文本主要用于展示与生成反馈。

### 五、实验设计、性能与前端

#### Q19 · 三组实验公平吗？有没有看见测试答案？

三组从同一份故障工程的全新副本开始，执行相同的基线测试，用相同验收条件打分。单文件组按问题与文件的词项重合选一个文件，单轮 AST 组用符号检索，完整组允许失败反馈与多次修复。三个组都跑 pytest 才能核算回归，单轮策略没有第二次根据测试结果改写补丁的机会。

需要主动说明两个限制。第一，v1 在全量符号上排序，之后才排除测试文件，测试符号可能间接改变排名。第二，完整组在后续轮次会看到失败测试名和错误摘要。要严格检验泛化，我会保留未参与规则开发的项目，并增加修复器完全看不到的独立验收测试。

**现场证据**　对比[题目清单格式](../backend/benchmark/catalog.py)、[上下文选择](../backend/engine/context.py)和[三策略调度](../backend/benchmark/run_swe_eval.py)。可以展示[评测证据测试](../tests/test_evidence.py)怎样检查同题各组的基线一致性。

#### Q20 · Pass@3 的 44% 怎么算？提升能全部归功于反思算法吗？

这里的 Pass@k 表示每题按固定策略最多尝试 k 次，累计有多少题通过整套测试。首批 v1 完整组第一轮通过 3 题，第二轮新增 2 题，第三轮新增 6 题，因此三轮内共通过 11/25，等于 44%。两种单轮策略最多尝试一次，它们的 Pass@3 和 Pass@1 相同。这套定义只描述当前有序重试流程。

相较单轮 AST，完整组多了 8 题，也多了尝试预算。要量化反馈本身的贡献，应加入同样允许三次、只换候选但不读失败反馈的对照组，逐题比较哪些项目改变结果。

**现场证据**　查看 [`aggregate`](../backend/benchmark/metrics.py) 和[第三轮之后成功不计入 Pass@3 的测试](../tests/test_benchmark.py)。差异用 **32 个百分点** 表述最清楚。

#### Q21 · 语法合法率 100%，为什么回归率高达 88%？

这两个指标回答不同问题。v1 完整组 64 个候选均能精确应用并通过 Python 编译。按项目看，25 题中有 22 题在至少一轮弄坏了原本通过的测试。按补丁看，64 次尝试中有 45 次发生这种情况。总共撤销了 53 次修改，其中还有 8 次没有新增回归，却也没有修好原缺陷。**通过编译只是第一道检查。**

**现场证据**　在[评测聚合逻辑](../backend/benchmark/metrics.py)中区分 `syntax_ok`、`regressions` 和 `passed`。完整组尝试次数多，出现过回归的概率也会受次数影响。面试时同时报回归发生次数、最终成功数和撤销行为。

#### Q22 · 说一道失败题。你怎么判断是定位错了，还是补丁生成错了？

023 号题把带端口的镜像名拆错了。输入 `infra:registry.local:5000/tools/builder:v3` 应从左边切出团队名，再从右边切出版本标签，保留仓库地址中的端口。v1 前两轮改了目录的列表写入和去重条件，目标偏离了解析函数。第三轮找到了 `parse_release`，却把第一次切分改成从右边切，导致后续拆分失败。这一轮是选错了表达式。

我会分别记录正确函数是否进入候选、正确编辑是否生成、正确编辑排在第几位。还要把原始报错与补丁新增的异常分开，避免后一轮围绕上一轮制造的错误继续搜索。

**现场证据**　对照[解析代码](../backend/benchmark/repos/023_release_label/image_reference.py)、[带端口和缺字段的测试](../backend/benchmark/repos/023_release_label/test_releases.py)与[失败反馈提取](../backend/engine/feedback.py)。v1 将失败测试名和生产代码栈位置加入查询，不能自动证明哪个栈帧是根因。

#### Q23 · 多轮修复慢多少？如果仓库变大，优先优化哪里？

首批记录里，单轮 AST 组每题耗时中位数为 681 毫秒，完整组为 1,329 毫秒。完整组每题平均生成 2.56 个补丁。该计时来自 Windows 本机、微型仓库、并发评测中的单任务记录，包含图执行和测试，未覆盖全部外层准备时间。它不能代表生产仓库的服务延迟。

我会先用节点事件和 pytest 自身耗时区分索引、快照复制、进程启动和用例执行。索引耗时大时按内容变化更新受影响模块，测试耗时大时先筛选相关用例排除明显错误，最终验收仍跑全套测试。优化前后固定仓库、并发度和机器，分别报告首次运行与重复运行的耗时分布。

**现场证据**　查看 [`Runtime.elapsed` 与 `Runtime.tests`](../backend/graph/nodes.py)、[工作区复制](../backend/sandbox/workspace.py)和[子进程计时](../backend/sandbox/runner.py)。下方的复算脚本从历史记录读取本题所用中位数。

#### Q24 · 为什么用 SSE？网络断开会不会丢审批记录？

修复日志主要从服务端流向浏览器，人工决定通过单独的 POST 返回，所以我选了 SSE，也就是服务器发送事件。服务端按任务和递增序号把事件写入 SQLite，重连时取 `after` 与 `Last-Event-ID` 的较大值，继续发送更新的事件。浏览器也按序号忽略重复消息。审批决定另外记在补丁审计表中。

**现场证据**　看[事件路由](../backend/main.py)、[SQLite 记录与查询](../backend/history.py)和[真实断连后恢复的测试](../tests/test_api.py)。当前方案用数据库轮询和进程内工作线程，适用于单机使用。浏览器断线可以续读，后端进程退出后只能查看历史，无法接管原来的工作线程。

#### Q25 · GitHub Pages 里能点击审批，是否意味着浏览器运行了 pytest？

公开页面读取真实运行导出的事件序列。暂停、倍速和审批控制浏览器展示到哪一步，不会重新执行 Python，也不会把观众的决定写入原始记录。本机运行时才会提交任务、连接 SSE、等待服务端审批并实际运行 pytest。两种模式共享事件类型，便于用相同的界面核对每一轮补丁与测试结果。

**现场证据**　比较 [`useRun` 的两个数据来源](../frontend/src/useRun.ts)、[离线浏览器测试](../frontend/e2e/demo.spec.ts)和[本机审批、历史与受信任项目测试](../frontend/e2e/live.spec.ts)。现场先用演示页说明交互，再在本机展示任务 ID、审批记录和可下载补丁。

## 两分钟复算首批结果

在包含完整 Git 历史的仓库根目录运行下面的 Python 代码。它仅读取首批归档，不切换分支，也不改写当前评测结果。浅克隆若缺少该提交，可从上方的原始记录链接下载同一份 JSON。

```python
import json
import statistics
import subprocess
from collections import Counter

raw = subprocess.check_output(["git", "show", "52984f1:backend/benchmark/results.json"])
runs = json.loads(raw)["versions"]["v1"]["runs"]
full = [row["RepoPilot-Full"] for row in runs.values()]
attempts = [a for r in full for a in r["attempts"]]
for a in runs["021"]["RepoPilot-Full"]["attempts"]:
    print(a["number"], a["target"], a["passed"], a["rolled_back"], a["regressions"])
print("项目与尝试", len(full), len(attempts))
print("基线通过与失败", sum(len(r["baseline_passed"]) for r in full),
      sum(len(r["baseline_failed"]) for r in full))
print("首次通过轮次", Counter(a["number"] for a in attempts if a["passed"]))
print("曾有回归的项目", sum(any(a["regressions"] for a in r["attempts"]) for r in full))
print("回归尝试与回滚", sum(bool(a["regressions"]) for a in attempts),
      sum(a["rolled_back"] for a in attempts))
for strategy in ("SingleShot-AST", "RepoPilot-Full"):
    print(strategy, statistics.median(r[strategy]["duration_ms"] for r in runs.values()), "ms")
```

遇到复现结果与面试数字不一致，先确认提交、题库指纹、策略版本和预算。重新运行时计时会变化，判断修复行为是否一致还要看测试 ID、补丁内容、回归与最终状态。系统导读见[架构与代码走读](ARCHITECTURE_AND_WALKTHROUGH.md)。
