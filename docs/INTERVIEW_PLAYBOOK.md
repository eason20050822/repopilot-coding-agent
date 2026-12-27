# RepoPilot-Agent 面试手册

先用 021 号站台题展示一次回滚，再用 Q19–Q23 讲清哪些结果能复现、哪些结论还缺证据。现场可直接打开 [v1 三轮回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=021&version=v1) 和 [v2 两轮回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=021&version=v2)。本机实跑命令见 Q04。

## 30 秒开场

> 我用 LangGraph 编排 Python 代码修复，用 MCP 提供六个工具。比如站台换班时两班车同时显示，v1 误改两次，靠 pytest 发现回归、撤回补丁，第三轮才改对。v2 更新了检索和候选排序，第二轮就通过了。在 40 个自建项目上，本地引擎从修好 11 题提升到 26 题。但参与调优的 25 题全过，新增 15 题只过了 1 题，规则对新问题的适应性还很有限。

## 三套简历写法

每套按 STAR 顺序交代问题、目标、行动和结果。根据岗位挑一套，保留能现场演示的部分。

### A · Coding Agent 与算法工程

- 针对跨文件定位偏差和单次补丁误改，用 Python AST 建立调用图，结合 BM25 排序与 pytest 失败线索，在 LangGraph 中实现最多三轮定位、修补和回滚。40 个自建微型项目上，本地引擎 Pass@3 从 v1 的 27.5% 提至 v2 的 65%（开发题 25/25，新增题 1/15）。

### B · 智能体工具与后端工程

- 为让外部客户端在受控副本中读写代码，使用 FastMCP 封装 6 个带输入输出约束的工具，支持 stdio 与 Streamable HTTP，以修订号拒绝过期请求。在 001 号运费项目的 HTTP 集成测试中应用一行补丁，将 5 项通过、2 项失败修至 7 项全部通过，原仓库保持不变。

### C · 评测与可观测性

- 为追踪错误补丁的影响，在 40 个自建 Python 微型项目上完成双版本、三策略共 240 次运行，用 FastAPI SSE、SQLite 和 React 记录并回放逐轮补丁与测试结果。v2 完整流程共生成 67 份补丁，回滚 41 份，其中 30 份破坏了原本通过的测试。

### 数字从哪里来

[当前报告](SWE_BENCH_REPORT.md)对应[逐轮原始记录](../backend/benchmark/results.json)。40 个项目的基线共 256 个 pytest 测试项，164 项通过、92 项失败。表中通过和回归按项目统计，补丁按实际生成次数统计。

| 版本 | 策略 | 首轮通过 | 三轮内通过 | 生成补丁 | 曾出现回归 |
| --- | --- | ---: | ---: | ---: | ---: |
| v1 | Baseline-SingleFile | 1/40 | 1/40 | 37 | 30/40 |
| v1 | SingleShot-AST | 3/40 | 3/40 | 40 | 34/40 |
| v1 | RepoPilot-Full | 3/40 | 11/40 | 106 | 37/40 |
| v2 | Baseline-SingleFile | 4/40 | 4/40 | 34 | 23/40 |
| v2 | SingleShot-AST | 17/40 | 17/40 | 38 | 14/40 |
| v2 | RepoPilot-Full | 18/40 | 26/40 | 67 | 18/40 |

[首批历史报告](https://github.com/eason20050822/repopilot-coding-agent/blob/52984f1a56fb694785b51088a54746b04577ffb3/docs/SWE_BENCH_REPORT.md)中的 v1 完整组为 11/25（44%）。扩容后两版都在相同的 40 题上重跑，v1 的分母随之变为 40。以上均为自建题、本地确定性引擎的实测结果，不能当作官方 SWE-bench 或商业大模型成绩。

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

#### Q04 · 同一个站台故障，为什么 v1 要三轮、v2 只要两轮？

021 号站台题中，G3 的展示区间是 `[12:10, 12:20)`，G5 是 `[12:20, 12:35)`。交接瞬间应只显示 G5，但 G3 没有消失。基线 5 项通过、2 项失败，分别是换班时刻和末班车结束时刻。每次失败都回滚，下一轮从相同的原始代码出发。

| v1 轮次 | v2 轮次 | 试过的改动 | 验证结果 |
| ---: | ---: | --- | --- |
| 1 | 跳过 | `Slot.__post_init__` 将 `self.start >= self.end` 改为 `self.start > self.end` | 零时长时段变得合法，`test_invalid_slot` 新失败，回滚 |
| 2 | 1 | `Slot.visible` 将 `instant < self.start` 改为 `instant <= self.start` | 首分钟被排除，`test_visible_from_first_minute` 新失败，回滚 |
| 3 | 2 | `Slot.visible` 将 `instant > self.end` 改为 `instant >= self.end` | 到结束时刻就隐藏车辆，7 项全过 |

v2 在[符号排序](../backend/indexer/ranking.py)时降低 `__post_init__` 的权重。对照首轮的 `LOCALIZE` 日志，v1 选中了 `__post_init__`，v2 的三个片段里没有它。v2 从 `visible` 开始，仍需一次回滚才能区分起点和终点。单题轨迹能说明尝试次序，组件贡献看 Q20。

**现场证据**　展示[原始时段判断](../backend/benchmark/repos/021_platform_board/platform_slots.py)和[站台测试](../backend/benchmark/repos/021_platform_board/test_board.py)。在仓库根目录激活已安装开发依赖的虚拟环境，依次运行以下命令。

```powershell
python -m backend --case 021 --version v1 --runner langgraph
python -m backend --case 021 --version v2 --runner langgraph
```

两次都应显示 `passed`，分别经过 3 轮和 2 轮。可追加 `--verbose` 查看 pytest 原文，或在 [v1 事件记录](../frontend/public/data/runs-v1/021.json)与 [v2 事件记录](../frontend/public/data/runs/021.json)中查找 `regressions`。

#### Q05 · 人工审批如何防止重复点击、错批下一轮和无限等待？

HITL 指在自动流程中保留人的决策点。我把待审补丁与任务 ID、尝试轮次绑定。工作线程在条件变量上等待，接口只接收当前轮的首次有效决定。过期或重复审批返回 HTTP 409。默认等待上限是 600 秒，超时不会应用补丁。等待会占用一个工作线程，因此并发容量是真实约束。

**现场证据**　从 [`Service.respond`](../backend/service.py) 看轮次判断和互斥，再看[审批超时与并发竞争测试](../tests/test_service.py)。服务重启后，旧任务会被标记为中断，SQLite 保留审批和事件记录，临时工作区无法从日志自动重建。

### 二、代码定位与模型选择

#### Q06 · AST 索引怎么跨文件找到出错的函数？

AST 是抽象语法树。索引器先把每个 Python 文件解析成语法树，记录类、函数、签名、行号和作用域中的名字绑定，再把导入别名与调用位置连到仓库里的定义。图上每条调用边都能指回源码行。比如 001 号题的入口是运单预订，重量上限却由另一个文件的 `Offer.accepts` 判断。

**现场证据**　打开 [`Module` 和 `link`](../backend/indexer/analysis.py)、[符号索引](../backend/indexer/index.py)以及[运费判断](../backend/benchmark/repos/001_freight_fit/tariffs.py)。静态解析不会导入目标模块。运行时替换的方法、动态属性访问和星号导入都可能导致漏边，调用图不能当作完整执行轨迹。

#### Q07 · BM25、符号精确命中和一跳扩展分别解决什么问题？

BM25 按词项相关度排序。稀有词更有辨识度，重复词的收益逐渐饱和，长度归一化能减小长函数的天然优势。两版都用文件路径、限定名和局部源码建检索文档，符号名完整命中时加 8 分。调用边只传播一跳，多个邻居取最大加分，避免公共函数把同一条线索反复传出去。

v1 双向都传 30%。v2 从调用者向被调用者传 52%，反向传 19%。例如故障描述提到入口函数时，其下游实现会获得更高权重。v2 还对命中生产代码栈帧的函数加分，越接近栈底权重越高。

**现场证据**　查看 [`_bm25` 与 `rank`](../backend/indexer/ranking.py)，两版均使用 `k1=1.5`、`b=0.75`。用 [`test_exact_symbol_match_and_one_hop_only`](../tests/test_indexer.py) 讲解一跳限制。

#### Q08 · Repo Map 能节省多少上下文？怎么测量？

Repo Map 是文件、符号和依赖关系的简明目录。v2 在常规符号检索路径中最多选 3 个生产代码片段，另附片段间的调用关系和相关字段。每题计算 `1 - 最后一轮入选上下文估算量 / 全部生产代码估算量`，再对 40 题求均值。v2 完整组节省 33.18%，单文件组节省 48.52%，但单文件组只通过 4 题。压缩率需要和修复率一起看。

**现场证据**　[`estimate_tokens` 与 `select_context`](../backend/engine/context.py) 将连续的英文字母、数字和下划线按每段最长 8 个字符计数，其余非空白字符逐个计数。指标不含问题描述、历史反馈和各轮累计开销。核算费用时还需要具体模型的分词器和服务端用量。

#### Q09 · 没有模型密钥还能修代码，是否给每道题写了答案？

本地引擎解析生产代码片段，按 AST 结构生成候选，例如改变边界比较、修正除法取整、区分零值和缺失值。v2 还会检查调用参数、异步任务顺序等结构，结合问题词项、检索名次和失败线索评分，跳过已试过的 Diff。候选生成器不接收题号，但规则开发参考过前 25 题，对相似缺陷有偏好。

新增题里只有 033 通过。承运商按提交顺序排列，报价却按完成顺序返回，响应颠倒时价格会贴错商家。v2 把 `zip(carriers, asyncio.as_completed(jobs))` 改为 `zip(carriers, jobs)`，让已启动的任务按原顺序配对。030 号题则没有生成可用候选。

**现场证据**　核对[基础规则](../backend/engine/operators.py)、[结构化编辑](../backend/engine/semantic.py)、[候选评分](../backend/engine/scoring.py)、[局部替换](../backend/engine/local.py)和 [033 号回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=033&version=v2)。`_splice` 按 UTF-8 字节偏移定位修改范围，避免源码中有中文时切错字符。

#### Q10 · 如何接入兼容的远程模型？请求失败会不会污染结果？

服务端从环境变量读取端点、模型名和密钥。远程模式向 `/chat/completions` 发送问题、选中的片段和有限的上轮反馈，要求返回最小 Unified Diff。响应还要经过同一条审批、补丁校验、编译和测试路径。远程调用失败会明确报告错误，避免把本地规则结果记在远程模型名下。

**现场证据**　看[端点检查](../backend/config.py)、[HTTP 适配器](../backend/engine/remote.py)和[协议测试](../tests/test_models.py)。测试用 `httpx.MockTransport` 验证请求格式、错误脱敏和响应解析。两版基准都没有调用真实厂商，不能据此承诺可用性、成本或时延。远程模式会发送代码和失败摘要，运行前需要确认项目允许外发。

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

**如果面试官追问进程崩溃**　我会先分清文件回滚和审计持久化。工作区是临时副本，原项目不会被修复器直接改写。SQLite 里每条已确认的回滚都随事件落库。若进程在批准后、写入结论前退出，重启时记录中断，不能据此声称通过了测试。[这个测试](../tests/test_recovery_process.py)会让子进程在第二轮审批时退出，再从原数据库验证第一轮的回滚结果。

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

**现场证据**　看 [`apply_and_verify`](../backend/graph/nodes.py)、[`Results` 的测试报告钩子](../backend/sandbox/_worker.py)和[跳过模块仍不能通过的用例](../tests/test_collection_guard.py)。收集时报错的文件没有具体测试项标识，因此我要求修复后同一文件至少有一项通过。结果来自结构化测试报告，终端文本主要用于展示与生成反馈。

**继续追问时**　我还把已有成功补丁去重，交给一组事后编写的[补充用例](../backend/benchmark/acceptance/)复验。31 项里有 30 项在原始项目上失败，应用 26 份归档补丁后全部通过。这提高了我对这批修复的信心。选题时已经知道哪些题修复成功，不能用这组结果估算陌生项目的成功率。[逐题清单](../backend/benchmark/acceptance.json)和[重放脚本](../backend/benchmark/verify_patches.py)可以现场核对。

### 五、实验设计、性能与前端

#### Q19 · 三组实验公平吗？有没有看见测试答案？

三组都从全新的故障项目副本开始，用同一批 pytest 核对基线、验收和回归。单文件组按问题与文件的词项重合选一个文件，单轮 AST 组检索符号，完整组允许根据失败反馈重新检索，最多尝试三次。v2 完整组从首轮就能用基线失败名、异常类型和生产代码栈帧，单轮 AST 组没有这些线索。两组既有信息差，也有预算差。

两版都不把测试文件作为补丁目标。v1 排序后才排除测试符号，词频可能受其影响。v2 排序前就过滤测试符号，但诊断用例和最终验收用例仍是同一套。下一步应增加修复过程中不可见的独立验收测试。

| 完整流程 | 开发题 001–025 | 新增题 026–040 | 合计 |
| --- | ---: | ---: | ---: |
| v1 | 11/25 | 0/15 | 11/40 |
| v2 | 25/25 | 1/15 | 26/40 |

前 25 题参与过调优。在 [`760782a`](https://github.com/eason20050822/repopilot-coding-agent/commit/760782a84b1dee79ebf2fec84b6ed37732cc1a76) 固定 v2 算法后，由未读取求解器的独立智能体编写新增题。034 首测发生进程超时，之后给异步等待加了时限，生产代码和断言未改，两版均重跑。新增题只有 033 通过，**1/15（6.67%）** 是评估规则迁移能力时必须交代的数字。

**现场证据**　对照[上下文选择](../backend/engine/context.py)、[失败线索提取](../backend/engine/feedback.py)、[基线复现节点](../backend/graph/nodes.py)和[同题基线一致性测试](../tests/test_evidence.py)。

#### Q20 · Pass@3 的 65% 怎么算？能把提升归功于失败反馈吗？

这里按固定顺序最多试三次，统计通过全部验收的项目占比。v2 完整组首轮通过 18 题，第二轮新增 8 题，第三轮没有新增，共 26/40。v1 完整组三轮分别新增 3、2、6 题，共 11/40。两版在相同题库上相差 **37.5 个百分点**。对比同版单轮 AST，v2 完整组多通过 9 题，其中 001 在首轮就多通过了，另 8 题来自第二轮。单轮组最多尝试一次，两列通过率相同。

为了区分组件影响，我在同一三轮预算下每次只改变一项。对照实验用 Python 驱动，先逐题核验完整 v2 与 LangGraph 主实验的补丁、测试 ID 和回滚结果一致。下表每行均为 40 题。

| 实验条件 | 首轮通过 | 三轮内通过 | 曾出现回归 | 相比完整 v2 少通过的题 |
| --- | ---: | ---: | ---: | --- |
| 完整 v2 | 18 | 26 | 18 | 无 |
| 换用 v1 候选生成与评分 | 4 | 11 | 35 | 15 题，含 033 |
| 换用 v1 索引与检索 | 18 | 24 | 19 | 010、012 |
| 去掉调用边，保留符号检索 | 18 | 25 | 18 | 002 |
| 去掉失败线索，仍排除已试补丁 | 17 | 26 | 18 | 无 |
| 重试时不优先探索新符号 | 18 | 24 | 18 | 005、010 |

候选生成与评分这一项的替换影响最大。去掉失败线索后，001 从首轮通过变为第二轮通过，最终通过的题目集合保持不变。现有数据支持它在该题上节省了一次尝试，无法证明它提高了总体 Pass@3。各项会相互影响，差值不能相加。

**现场证据**　查看[指标公式](../backend/benchmark/metrics.py)、[三轮上限测试](../tests/test_benchmark.py)、[五项替换的实现](../backend/benchmark/controls.py)和[逐题对照数据](../backend/benchmark/controls.json)。

**如果面试官追问「题面已有函数名，去掉还能修吗」**　我把 40 个问题转成中文用户报障，再给每条报障配一份只多写一个入口名的版本。v2 两边都是 22/40，但逐题比对就能看到，007 和 009 受益，003 和 011 反而失败。例如 003 的前两轮完全一样。第三轮，带入口名的版本改了工资计算入口的日期校验，没修好。只描述现象的版本找到了下层的日期枚举，补算最后一天。这说明要跟踪哪一轮把预算用在哪个候选上。它也不能证明英文和中文同样好，因为中英文之间还改了措辞。[对照脚本](../backend/benchmark/issue_variants.py)和[实测记录](../backend/benchmark/issue_variants.json)可复查。

#### Q21 · 语法合法率 100%，为什么仍有 45% 的题出现过回归？

v2 完整组的 67 份候选补丁都能精确应用并通过编译。按题看，18/40 至少一轮丢失了原先通过的测试。按补丁看，30/67 引入了回归。所有 41 份未通过验收的补丁都撤销了，其中还有 11 份没有新增回归，却没修好原缺陷。即使某题最后修好，中途的回归也会记入统计，021 就是例子。

**现场证据**　对照 [`apply_and_verify`](../backend/graph/nodes.py) 中的 `syntax_ok`、`regressions`、`passed` 和 `rolled_back`。v1 完整组有 37/40 的题出现过回归，v2 为 18/40。两版实际尝试次数也从 106 次降至 67 次，解读时应一起报告。

#### Q22 · 说一道失败题。怎样区分定位错误与补丁生成错误？

我会先对照实际检索片段与[独立标注的参考函数](../backend/benchmark/locations/)。首轮前三命中数从 v1 的 37 题降至 v2 的 35 题，放宽到任一轮则从 38 题升至 40 题。新增的 15 题中，v2 都曾检索到参考函数，8 题生成过针对该函数的候选，只有 1 题通过。说明首轮排序仍有改进空间，也值得优先检查候选覆盖范围。参考函数只是一个合理位置，不能排除其他修法。

新增题 026 有 10 台相机。前一单归还 6 台的当天，后一单取走 4 台，峰值占用应为 6 台。程序只按日期排序，若先录入后一单，同日取走就排在归还之前，峰值被算成 10 台。

v2 三轮都找对了 `peak_usage`，却先放宽了区间相交条件，又分别颠倒了起点和终点的截取函数。每次都破坏了 `test_bookings_touching_only_the_query_endpoints`，全部回滚。现有 `tie-order` 规则能改写 `sorted` 里已有的次排序键，这里是只按日期原地 `sort`，缺少相应编辑。下一步可验证同日先归还再取走的候选，并交换两单的录入顺序做回归检查。

**现场证据**　对比[三轮失败回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=026&version=v2)、[峰值计算](../backend/benchmark/repos/026_gear_rental/rental_ledger.py)、[交接与端点用例](../backend/benchmark/repos/026_gear_rental/test_rental_calendar.py)和[排序规则](../backend/engine/semantic.py)。复盘时分别检查正确函数是否入选、正确修改能否生成、生成后是否排进前三轮。

#### Q23 · 多轮修复慢多少？如果仓库变大，优先优化哪里？

本次 40 题的 v2 记录里，单轮 AST 组单题耗时中位数为 901 毫秒，完整组为 998.5 毫秒。完整组平均每题生成 `67 / 40 = 1.675` 份补丁，分母包括没有候选的题。计时来自 Windows 本机并发评测，包含图执行和测试，未覆盖全部外层准备时间。两组中位数之差不能当作多试一轮的耗时。

我会先用节点事件和 pytest 自身耗时区分索引、快照复制、进程启动和用例执行。索引耗时大时按内容变化更新受影响模块，测试耗时大时先筛选相关用例排除明显错误，最终验收仍跑全套测试。优化前后固定仓库、并发度和机器，分别报告首次运行与重复运行的耗时分布。

**现场证据**　查看 [`Runtime.elapsed` 与 `Runtime.tests`](../backend/graph/nodes.py)、[工作区复制](../backend/sandbox/workspace.py)和[子进程计时](../backend/sandbox/runner.py)。文末脚本可复算归档的中位数。

#### Q24 · 为什么用 SSE？网络断开会不会丢审批记录？

修复日志主要从服务端流向浏览器，人工决定通过单独的 POST 返回，所以我选了 SSE，也就是服务器发送事件。服务端按任务和递增序号把事件写入 SQLite，重连时取 `after` 与 `Last-Event-ID` 的较大值，继续发送更新的事件。浏览器也按序号忽略重复消息。审批决定另外记在补丁审计表中。

**现场证据**　看[事件路由](../backend/api.py)、[SQLite 记录与查询](../backend/history.py)和[真实断连后恢复的测试](../tests/test_api.py)。当前方案用数据库轮询和进程内工作线程，适用于单机使用。浏览器断线可以续读，后端进程退出后只能查看历史，无法接管原来的工作线程。

#### Q25 · GitHub Pages 里能点击审批，是否意味着浏览器运行了 pytest？

公开页面读取真实运行导出的事件序列。暂停、倍速和审批控制浏览器展示到哪一步，不会重新执行 Python，也不会把观众的决定写入原始记录。本机运行时才会提交任务、连接 SSE、等待服务端审批并实际运行 pytest。两种模式共享事件类型，便于用相同的界面核对每一轮补丁与测试结果。

**现场证据**　比较 [`useRun` 的两个数据来源](../frontend/src/useRun.ts)、[离线浏览器测试](../frontend/e2e/demo.spec.ts)和[本机审批、历史与受信任项目测试](../frontend/e2e/live.spec.ts)。现场先用演示页说明交互，再在本机展示任务 ID、审批记录和可下载补丁。

## 两分钟复算 40 题结果

在仓库根目录用 PowerShell 运行。脚本只读两份 JSON，从每题的尝试记录复算，跳过已汇总的 `metrics`。`rounds` 显示各轮首次通过的题数，`lost` 列出替换组件后失去的通过题。

```powershell
@'
import json
from collections import Counter
from pathlib import Path
from statistics import median

root = Path("backend/benchmark")
main = json.loads((root / "results.json").read_bytes())
controls = json.loads((root / "controls.json").read_bytes())
assert main["source_sha256"] == controls["source_sha256"]

def summarize(name, runs):
    attempts = [a for r in runs.values() for a in r["attempts"]]
    passed = {i: a["number"] for i, r in runs.items()
              for a in r["attempts"] if a["passed"] and a["number"] <= 3}
    regressions = sum(any(a["regressions"] for a in r["attempts"]) for r in runs.values())
    print(name, "solved", len(passed), "/", len(runs), "rounds", dict(Counter(passed.values())),
          "regressed", regressions, "patches", len(attempts),
          "bad patches", sum(bool(a["regressions"]) for a in attempts),
          "rollbacks", sum(a["rolled_back"] for a in attempts))
    return set(passed)

for version, experiment in main["versions"].items():
    rows = experiment["runs"]
    for strategy in rows["001"]:
        runs = {i: row[strategy] for i, row in rows.items()}
        solved = summarize(version + " " + strategy, runs)
        print("median ms", median(r["duration_ms"] for r in runs.values()))
        if strategy == "RepoPilot-Full":
            new = sorted(i for i in solved if int(i) > 25)
            print("development", len(solved) - len(new), "new", new)
            if version == "v2":
                reference = solved

for arm, records in controls["arms"].items():
    solved = summarize(arm, records["runs"])
    print("lost", sorted(reference - solved), "gained", sorted(solved - reference))
'@ | python -
```

要重新执行 pytest 并核验两份结果，可按 [README](../README.md) 运行以下命令。`--check` 会比对已发布结果，保留现有报告与回放。耗时会随机器负载变化，判断修复行为是否复现要看题库指纹、测试 ID、补丁内容和最终状态。

```powershell
python -m backend.benchmark.run_swe_eval --check
python -m backend.benchmark.controls --check
```

从源码追踪一次运行，参见[架构与代码走读](ARCHITECTURE_AND_WALKTHROUGH.md)。
