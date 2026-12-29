# RepoPilot-Agent 面试手册

[看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval) · [45 题复盘](V3_CASEBOOK.md) · [主评测](V3_REPORT.md) · [7B 四协议实测](#harness-v4) · [源码导读](ARCHITECTURE_AND_WALKTHROUGH.md)

## 30 秒开场

> 我做了一个能在临时副本里复现 Python 缺陷、提补丁并跑 pytest 的智能体。LangGraph 负责审批和失败重试，MCP 暴露六个代码工具。v2 在新增的 15 题只修好 1 题，我回放后发现 15 题都曾找到正确函数，7 题甚至改过那个函数却没修好。于是我让 v3 跟踪变量和调用之间的关系，一次可以提交多处相关修改。旧题全部通过后，我先冻结算法，再出 30 题。v3 修好 3 题，v2 修好 1 题。新题最难的仍是生成符合业务约束的修改。

## 三分钟现场演示

1. **前 45 秒**　打开 [v2 旧新增组](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v2)，在「按结果看题」点「改到参考函数仍失败」。第一题 [026](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v2&case=026) 要求同日先归还再取走，v2 却一直在改区间端点。展开「候选复核」看其余候选。切换 v3，查看同一题的第二排序键和额外验收。
2. **接下来 60 秒**　在 [034 的 v3 工作台](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3)查看「候选排序」。解释旧异步任务迟到时，为什么禁止它写缓存还不够，它也不能删掉新任务。用本机命令 `python -m backend --case 034 --version v3 --review` 逐轮批准。
3. **最后 75 秒**　切到[新盲测的 056](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=056)看同一类约束的迁移，再打开 [054](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=054)讲部分修复为何被撤销。展示单轮 AST 与完整流程的通过题、提案次数和回归差距。

**面试偏大模型时**，最后 75 秒可换成[四协议漏斗](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4)。先点「结构化函数体」看 55 次包装错误，再点「v4 行级编辑」对比可编译次数和进入测试的项目数。最后打开 [051 的三轮补丁](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4&case=051)，展示两条失败断言转绿后，哪一条原本通过的测试迫使系统回滚。[45 秒口述稿与追问](#harness-v4)

<a id="三套简历写法"></a>

## 四套简历写法

每套交代遇到的故障、工程目标、具体行动和可核对的结果。按自己能独立讲清的部分选择。

### A · Coding Agent 与算法工程

- 针对代码检索命中后仍改错操作的问题，结合 AST 调用图、失败用例行覆盖和状态读写关系，构造可跨多个位置的补丁，在 LangGraph 中按测试反馈排序、验证与回滚。自建 40 题开发集三轮内通过数从 26 提至 40，冻结后另出 30 题，v2 与 v3 分别通过 1 题与 3 题。

### B · 智能体工具与后端工程

- 为让外部客户端在受控副本中读写代码，用 FastMCP 封装 6 个工具，支持 stdio 与 Streamable HTTP，以修订号拒绝过期请求。用 FastAPI、SSE 和 SQLite 实现逐轮审批、断线续读与补丁审计。运费项目的集成测试中，补丁使 5 项通过、2 项失败变为 7 项全过，原仓库保持不变。

### C · 评测与可观测性

- 为区分样本记忆与跨项目迁移，冻结求解器、单独封存新题与验收，在 70 个自建 Python 微型项目上完成三版本、三策略共 630 次实跑。React 看板可追溯 210 条完整流程，结合组件对照发现新题中单轮和多轮修好相同 3 题，提案量分别为 22 和 70。

### D · 小模型修复协议与验证

- 在本机用 Qwen2.5-Coder 7B 对比四种补丁协议。实现行级 JSON 编辑、语法与导入预检、按回归断言反馈，在同一批 30 题上将可编译回答从 26/90 提高到 34/90。整题仍为 0/30，完整回归测试拦住了两道只看原失败项就会误判成功的题。保留逐轮输入输出、用量和验证记录，支持离线复验。

### 口径速查

|样本|v2 三轮通过|v3 首轮通过|v3 三轮通过|v3 曾回归|v3 提案|
|---|---:|---:|---:|---:|---:|
|开发集 001–040|26/40|38/40|40/40|1/40|42|
|其中旧新增 026–040|1/15|14/15|15/15|1/15|16|
|冻结后盲测 041–070|1/30|2/30|3/30|27/30|70|

开发集已用于分析失误。盲测里也有类似机制。混合后的 43/70 只适用于列举工作量。面试要带上分母、提案上限、引擎种类和评测范围。主表是本地确定性引擎，不能写成官方 SWE-bench、生产仓库或商业模型的成绩。

## 追问与现场回答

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

BM25 按词项相关度排序。稀有词更有辨识度，重复词的收益逐渐饱和，长度归一化能减小长函数的天然优势。v1 和 v2 都用文件路径、限定名和局部源码建检索文档，符号名完整命中时加 8 分。调用边只传播一跳，多个邻居取最大加分，避免公共函数把同一条线索反复传出去。

v1 双向都传 30%。v2 从调用者向被调用者传 52%，反向传 19%。例如故障描述提到入口函数时，其下游实现会获得更高权重。v2 还对命中生产代码栈帧的函数加分，越接近栈底权重越高。

**现场证据**　查看 [`_bm25` 与 `rank`](../backend/indexer/ranking.py)，v1 和 v2 均使用 `k1=1.5`、`b=0.75`。用 [`test_exact_symbol_match_and_one_hop_only`](../tests/test_indexer.py) 讲解一跳限制。

#### Q08 · Repo Map 能节省多少上下文？怎么测量？

Repo Map 是文件、符号和依赖关系的简明目录。v2 在常规符号检索路径中最多选 3 个生产代码片段，另附片段间的调用关系和相关字段。每题计算 `1 - 最后一轮入选上下文估算量 / 全部生产代码估算量`，再对 40 题求均值。v2 完整组节省 33.18%，单文件组节省 48.52%，但单文件组只通过 4 题。v3 在开发集为 23.40%，新盲测为 24.53%。它增加了静态摘要，压缩率要与检索信息和修复率一起看。

**现场证据**　[`estimate_tokens` 与 `select_context`](../backend/engine/context.py) 将连续的英文字母、数字和下划线按每段最长 8 个字符计数，其余非空白字符逐个计数。指标不含问题描述、历史反馈和各轮累计开销。核算费用时还需要具体模型的分词器和服务端用量。

#### Q09 · 没有模型密钥还能修代码，是否给每道题写了答案？

本地引擎解析生产代码片段，按 AST 结构生成候选，例如改变边界比较、修正除法取整、区分零值和缺失值。v2 还会检查调用参数、异步任务顺序等结构，结合问题词项、检索名次和失败线索评分，跳过已试过的 Diff。候选生成器不接收题号，但规则开发参考过前 25 题，对相似缺陷有偏好。v3 开发时又看过旧新增的 15 题。[方案生成和排序](../backend/engine/v3/search.py)用生产片段、问题、覆盖与历史提案。规则存在归纳偏好，是否能迁移需要在冻结后另测。

在 026–040 里，v2 只有 033 通过。承运商按提交顺序排列，报价却按完成顺序返回，响应颠倒时价格会贴错商家。v2 把 `zip(carriers, asyncio.as_completed(jobs))` 改为 `zip(carriers, jobs)`，让已启动的任务按原顺序配对。当时 030 号题没有生成可用候选。

**现场证据**　核对[基础规则](../backend/engine/operators.py)、[结构化编辑](../backend/engine/semantic.py)、[候选评分](../backend/engine/scoring.py)、[局部替换](../backend/engine/local.py)和 [033 号回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=033&version=v2)。`_splice` 按 UTF-8 字节偏移定位修改范围，避免源码中有中文时切错字符。

#### Q10 · 如何接入兼容的远程模型？请求失败会不会污染结果？

服务端从环境变量读取端点、模型名和密钥。远程模式向 `/chat/completions` 发送问题、选中的片段和有限的上轮反馈，要求返回最小 Unified Diff。响应还要经过同一条审批、补丁校验、编译和测试路径。远程调用失败会明确报告错误，避免把本地规则结果记在远程模型名下。

**现场证据**　看[端点检查](../backend/config.py)、[HTTP 适配器](../backend/engine/remote.py)和[协议测试](../tests/test_models.py)。测试用 `httpx.MockTransport` 验证请求格式、错误脱敏和响应解析。三版主评测均未调用外部模型服务，不能据此承诺可用性、成本或时延。远程模式会发送代码和失败摘要，运行前需要确认项目允许外发。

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

执行器通过固定参数启动 Python 工作进程，后台线程持续读取输出，避免子进程被写满的管道卡住。日志保留有上限的尾部内容。超过时限后，Windows 使用 `taskkill /T /F`，Unix 使用独立进程组终止子进程，测试结果会带 `timed_out` 标志和返回码 124。历史评测器会遇到超时就中止。v3 仍要求每个基线正常完成，候选触发的超时则记为未通过，消耗一轮并回滚。首次采集因 v1 的 045 中断后，改用[独立记录器](../backend/benchmark/recording.py)，重新采集了全部 630 次。v3 完整流程在新题有 8 次这样的超时。

**现场证据**　看[进程、日志与超时处理](../backend/sandbox/runner.py)和[评测入口](../backend/benchmark/run_swe_eval.py)。现场只需执行已有的两项隔离测试。

```powershell
python -m pytest -q tests/test_sandbox.py -k "infinite_loop or log_cap"
```

#### Q18 · 测试全绿是否足以判定修好了？怎么防止少跑用例？

我记录基线每个 pytest 测试项的唯一标识，也叫 node ID。通过判定要求进程正常退出、没有失败和超时、有实际通过项，原有通过项全部保留，原先失败的具体测试项也要转为通过。原来通过的项若消失或被跳过，同样会记为回归。编译检查只能验证语法，测试覆盖范围之外的逻辑仍有风险。

**现场证据**　看 [`apply_and_verify`](../backend/graph/nodes.py)、[`Results` 的测试报告钩子](../backend/sandbox/_worker.py)和[跳过模块仍不能通过的用例](../tests/test_collection_guard.py)。收集时报错的文件没有具体测试项标识，因此我要求修复后同一文件至少有一项通过。结果来自结构化测试报告，终端文本主要用于展示与生成反馈。

**继续追问时**　对所有版本和策略按项目与补丁内容去重，45 份不同成功补丁都在新副本里通过了[补充用例](../backend/benchmark/acceptance/)。其中 v3 完整组 43 份补丁对应 49 个额外测试项，修改前失败 47 个，之后全部通过。盲测试题的额外检查在首次求解前封存，始终留在项目目录外。复验只针对成功补丁，不应重新计算原始分数。[核验结果](../backend/benchmark/experiments/acceptance.json)和[重放脚本](../backend/benchmark/v3_acceptance.py)可现场核对。

### 五、实验设计、性能与前端

#### Q19 · 三组实验公平吗？有没有看见测试答案？

三组都从全新的故障项目副本开始，用同一批 pytest 核对基线、验收和回归。单文件组按问题与文件的词项重合选一个文件，单轮 AST 组检索符号，完整组允许根据失败反馈重新检索，最多尝试三次。v2 完整组从首轮就能用基线失败名、异常类型和生产代码栈帧，单轮 AST 组没有这些线索。两组既有信息差，也有预算差。

三个版本均禁止把测试文件作为补丁目标。v1 排序后才排除测试符号，词频可能受其影响。v2 与 v3 在排序前过滤测试符号。v3 完整组额外利用基线生产行覆盖，失败测试名与生产栈帧也会提供信息。诊断和首次判分使用相同原测试。额外验收放在库外，求解器没有它的反馈。

在 [v2 固定](https://github.com/eason20050822/repopilot-coding-agent/commit/760782a84b1dee79ebf2fec84b6ed37732cc1a76)后出 026–040，v2 只有 033 成功。v3 研发看过这些失败，必须重新划分。先[固定求解器](https://github.com/eason20050822/repopilot-coding-agent/tree/v3-solver-freeze)，再由三个相互隔离的上下文各编写 10 题。首次推理前[封存 30 题](https://github.com/eason20050822/repopilot-coding-agent/tree/v3-blind-seal)并保留全部结果。上下文独立不保证作者模型家族独立，命题方式也不能代替真实项目抽样。

**现场证据**　对照[上下文选择](../backend/engine/context.py)、[失败线索提取](../backend/engine/feedback.py)、[基线复现节点](../backend/graph/nodes.py)和[同题基线一致性测试](../tests/test_evidence.py)。

#### Q20 · 旧版 v2 的 Pass@3 的 65% 怎么算？能把提升归功于失败反馈吗？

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

#### Q21 · v2 历史 40 题语法合法率 100%，为什么仍有 45% 的题出现过回归？

v2 完整组的 67 份候选补丁都能精确应用并通过编译。按题看，18/40 至少一轮丢失了原先通过的测试。按补丁看，30/67 引入了回归。所有 41 份未通过验收的补丁都撤销了，其中还有 11 份没有新增回归，却没修好原缺陷。即使某题最后修好，中途的回归也会记入统计，021 就是例子。

**现场证据**　对照 [`apply_and_verify`](../backend/graph/nodes.py) 中的 `syntax_ok`、`regressions`、`passed` 和 `rolled_back`。v1 完整组有 37/40 的题出现过回归，v2 为 18/40。两版实际尝试次数也从 106 次降至 67 次，解读时应一起报告。

#### Q22 · 说一道失败题。怎样区分定位错误与补丁生成错误？

我会先对照实际检索片段与[独立标注的参考函数](../backend/benchmark/locations/)。首轮前三命中数从 v1 的 37 题降至 v2 的 35 题，放宽到任一轮则从 38 题升至 40 题。新增的 15 题中，v2 都曾检索到参考函数，8 题生成过针对该函数的候选，只有 1 题通过。说明首轮排序仍有改进空间，也值得优先检查候选覆盖范围。参考函数只是一个合理位置，不能排除其他修法。

新增题 026 有 10 台相机。前一单归还 6 台的当天，后一单取走 4 台，峰值占用应为 6 台。程序只按日期排序，若先录入后一单，同日取走就排在归还之前，峰值被算成 10 台。

v2 三轮都找对了 `peak_usage`，却先放宽了区间相交条件，又分别颠倒了起点和终点的截取函数。每次都破坏了 `test_bookings_touching_only_the_query_endpoints`，全部回滚。现有 `tie-order` 规则能改写 `sorted` 里已有的次排序键，这里是只按日期原地 `sort`，缺少相应编辑。v3 检查一个列表的成对写入，识别同一时刻相反的变化量，生成第二排序键。[额外验收](../backend/benchmark/acceptance/test_026.py)对 120 种录入顺序和 28 个查询窗口分别核对峰值。

**现场证据**　对比[三轮失败回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=026&version=v2)、[峰值计算](../backend/benchmark/repos/026_gear_rental/rental_ledger.py)、[交接与端点用例](../backend/benchmark/repos/026_gear_rental/test_rental_calendar.py)和[排序规则](../backend/engine/semantic.py)。复盘时分别检查正确函数是否入选、正确修改能否生成、生成后是否排进前三轮。

#### Q23 · 多轮修复慢多少？如果仓库变大，优先优化哪里？

历史 40 题的 v2 记录里，单轮 AST 组单题耗时中位数为 901 毫秒，完整组为 998.5 毫秒。完整组平均每题生成 `67 / 40 = 1.675` 份补丁，分母包括没有候选的题。计时来自 Windows 本机并发评测，包含图执行和测试，未覆盖全部外层准备时间。两组中位数之差不能当作多试一轮的耗时。

我会先用节点事件和 pytest 自身耗时区分索引、快照复制、进程启动和用例执行。索引耗时大时按内容变化更新受影响模块，测试耗时大时先筛选相关用例排除明显错误，最终验收仍跑全套测试。优化前后固定仓库、并发度和机器，分别报告首次运行与重复运行的耗时分布。

**现场证据**　查看 [`Runtime.elapsed` 与 `Runtime.tests`](../backend/graph/nodes.py)、[工作区复制](../backend/sandbox/workspace.py)和[子进程计时](../backend/sandbox/runner.py)。文末脚本可复算归档的中位数。

#### Q24 · 为什么用 SSE？网络断开会不会丢审批记录？

修复日志主要从服务端流向浏览器，人工决定通过单独的 POST 返回，所以我选了 SSE，也就是服务器发送事件。服务端按任务和递增序号把事件写入 SQLite，重连时取 `after` 与 `Last-Event-ID` 的较大值，继续发送更新的事件。浏览器也按序号忽略重复消息。审批决定另外记在补丁审计表中。

**现场证据**　看[事件路由](../backend/api.py)、[SQLite 记录与查询](../backend/history.py)和[真实断连后恢复的测试](../tests/test_api.py)。当前方案用数据库轮询和进程内工作线程，适用于单机使用。浏览器断线可以续读，后端进程退出后只能查看历史，无法接管原来的工作线程。

#### Q25 · GitHub Pages 里能点击审批，是否意味着浏览器运行了 pytest？

公开页面读取三个版本、70 个项目的 210 条完整流程事件序列。暂停、倍速和审批控制浏览器展示到哪一步，不会重新执行 Python，也不会把观众的决定写入原始记录。本机运行时才会提交任务、连接 SSE、等待服务端审批并实际运行 pytest。两种模式共享事件类型，便于用相同的界面核对每一轮补丁与测试结果。

**现场证据**　比较 [`useRun` 的两个数据来源](../frontend/src/useRun.ts)、[离线浏览器测试](../frontend/e2e/demo.spec.ts)和[本机审批、历史与受信任项目测试](../frontend/e2e/live.spec.ts)。现场先用演示页说明交互，再在本机展示任务 ID、审批记录和可下载补丁。

### 六、v3 开发与盲测

#### Q26 · 新增的 15 题为什么只过了 1 题？

先区分首轮排序、历轮检索、实际提案和最终通过。v2 只把 3 个参考函数排在首位，12 个排在前三。历轮都算则命中 15 个，改过 8 个，通过 1 个。唯一成功的 033 复用了处理异步结果配对的能力。

- 026、027、028、035、037、038、039 进了参考函数，但缺少恰当操作。例如 027 将一个多字节字符切到两个输入块，改变切行方向无法修复解码。028 需要把独立的状态维度放回键里。
- 029、031、034、036、040 只改过别处。034 第二轮才找到真正的异步函数，尝试的修改仍是大小阈值。
- 030、032 根本没有可提交的差异。032 解包遍历回调，旧规则无法生成投递快照。

这是对轨迹的分类，不能把其中每一项都当作已证实的唯一因果。能否合成与能否优先选中，还需要组件对照。逐题原始改动和测试见[复盘表](V3_CASEBOOK.md)。

我把三轮实际检索到的代码固定下来，在新副本中逐一执行每份不同候选。共 86 份，原流程试过 34 份，额外检查 52 份。除了原本就通过的 033，其余全部失败。即使事先知道测试结果，仅重排这批候选也无法多通过一题。这不能排除换一条检索路径后出现新的候选。[候选明细](../backend/benchmark/experiments/candidate_audit.json)

#### Q27 · 怎样证明没有按题号硬编码？

我会打开[搜索入口](../backend/engine/v3/search.py)，从接口说明它看得到什么。排序器读生产片段、问题、失败栈、已计分的尝试和按行汇总的测试命中。题号只让外层装载仓库。参考函数和额外验收由评测器持有。生产 AST 能提供操作对象、键、写入点与现有的逆操作。规则只描述结构，不能把项目名、失败用例名或特定期望值写成答案。

可核对三类证据。第一，比较[求解器清单](V3_PROTOCOL.md)与仓库中的源文件。第二，在原开发集去掉业务提示并改文件、顶层类、顶层函数和测试函数名，v2 与 v3 的结果分别是 22/40 和 37/40。第三，真正冻结后出题。改名保留局部变量与方法名，结构也没变，不能证明普适性。3/30 的新题结果是更强的限制。

#### Q28 · 行覆盖如何影响决策？为什么要做消融？

设 F 为失败测试总数，f 和 p 分别为执行过某行的失败、通过测试数。每个用例最多给这一行一票。代码用 `f / sqrt(F * (f + p))` 表示可疑程度，分母无效时取零。比如 4 个失败均覆盖、没有通过项覆盖时为 1。如果另有 12 个通过项覆盖，就降到 0.5。先用函数内峰值帮助选片段，再给候选修改行评分。命中次数无法告诉我们需求里缺少什么逻辑。

[组件实跑](../backend/benchmark/experiments/controls.json)显示，移除行覆盖后，新盲测仍通过相同三题，提案 70 → 48，曾回归 27 → 17。这迫使我重新考虑覆盖信息的权重，也提示要关注无候选和更早停止对风险的影响。冻结后没有用这个结论重排原始成绩。

#### Q29 · 同一种写法，有时要冻结列表，有时取消又要立即生效，怎么处理？

对比 032 和 040。前者在派发开始时固定本轮名单，后来退订也应完成这一轮。后者只延后新订阅，取消则立即生效。冻结回调对象本身无法区分同一对象的两次订阅。后一种提案要保存注册键与对象，在调用前重新比对。两种计划都有语义前提，线索误导时仍会误选。[迭代与容器规则](../backend/engine/v3/collections.py)与[独立验收](../backend/benchmark/acceptance/test_040.py)可以对着讲。

#### Q30 · 讲一组从开发题迁移到盲测题的证据。

034 是旧任务覆盖新的缓存，056 则是门店菜单请求倒序完成。可复用的条件是存在按键登记的异步任务，在 await 之后既有结果写回又有清理。旧请求可以返回给自己的调用者，只有当前任务仍拥有槽位时才可改共享状态。056 首轮错改失效条件导致超时，次轮保护两个位置后通过。另一个迁移例子是 043，利用现有的反向操作撤销旧分类索引。

在同一批盲测上，去除静态关系摘要或换回旧候选逻辑都会失去这两题。切断调用图边只影响开发题 031。探测到两项复用不能证明面对陌生机制也可靠。[组件对照](V3_REPORT.md#控制变量与输入变体)与[异步生命周期代码](../backend/engine/v3/lifetime.py)可以分别核对。

#### Q31 · 明明第一次修改让四项失败变成一项，为什么仍然回滚？

054 的调音台快照共享了嵌套状态，同时撤销后重新编辑还要清除未来分支。首次深拷贝解决前者，旧重做记录仍然存在。工作区必须恢复原始版本，历史里可以记住这份有效进展。新提案只能复用无新增回归、减少原始失败且修改位置不冲突的计划，组合验证也消耗一次额度。本题随后误改了追加语义，再次失败。最终没有导出补丁。可现场打开 [054 的三轮记录](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=054&version=v3)。

#### Q32 · 更贵的多轮修复值得吗？

在 30 道新题上，单轮 AST 和完整流程都只通过 043、047、056。前者提案 22 次，12 题曾回归。后者提案 70 次，27 题曾回归。056 在单轮策略里直接通过，在完整流程中首轮超时后才修好。比较这两组，未看到更多通过题。若面试官要我做产品决策，我会先展示单轮结果，结合回归风险、是否有新证据和人工审批决定重试，再用下一批新项目验证这一决策。

#### Q33 · 从 1/30 到 3/30，能说泛化显著提升吗？

这 30 个项目中，两版共同通过 1 题，v3 单独通过 2 题，v2 单独通过 0 题，共同失败 27 题。双侧精确符号检验只有两个不一致样本，p = 0.50。v3 的 Wilson 95% 区间约为 3.46%–25.62%，还假设题目近似独立。21 种机制等权的补充统计为 4.76% → 9.52%。这些数字支持报告两个新增成功案例。要证明稳定改进，还需要更多跨来源、未经调参的新样本。

### 七、如何判断修复是否可信

#### Q34 · 为什么不把更多候选都交给测试选择？

先比较增加成本能带来多少额外成功。新盲测实际试过 70 份补丁。事后再测 172 份，只有 [061](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=061) 新通过了原测试。展开「v3 候选复核」，看排第四的修改。它把每个标签的占用从 `length + spacing` 改成 `length - spacing`。实际只应免掉最末尾的间距，不能让每个标签随间距增大而变窄。两项封存测试都拦住了它。盲测仍按正式预算记 3/30。把原测试当成无限次搜索的唯一判据，还可能挑中迎合少数样例的错误修改。

**可以继续追问**　v2 的检查覆盖实际检索结果产生的不同补丁。v3 只看每轮前 64 个基础计划中可渲染的补丁，以及已经尝试的跨轮组合。重新检索、合成新操作与更多组合都不在这个上界里。[复核代码](../backend/benchmark/candidate_audit.py)

#### Q35 · 前三种协议真的跑过吗？为什么 270 次回答仍然没有成功？

用 Qwen2.5-Coder 7B 的 Q4_K_M 权重和本机推理服务，固定温度 0、回答上限 2048 token。原生 Diff 有 47 次补丁块的行数与声明不符，完整函数模式有 77 次没返回唯一函数。前两组各 90 次，仅 3 次和 1 次能应用与编译。接着单独冻结一个结构化适配器。模型只选检索片段编号、生成函数体，程序保留签名，计算缩进和差异。能进入验证的回答变成 26/90，覆盖 16 题，10 题曾回归，最终仍是 0/30。格式错误减少，业务逻辑、跨函数协作和验证反馈仍有限制。

三种输出各跑了同样的 30 题，在主成绩已知之后才做，不能当作新的盲测。提示和排版也有变化，不能把所有差距归因于 JSON 约束。[模型报告](LOCAL_MODEL_RESULTS.md) · [转换器](../scripts/structured_bridge.py) · [离线核对](../backend/benchmark/model_report.py)

#### Q36 · 换一个项目来源，结论还成立吗？

在 [QuixBugs 子集](TRANSFER_RESULTS.md)中，v2 过 3/22，v3 过 2/22，结构化模型过 10/22。其中 `wrap` 能补全最后一行，但窄列下遇到行首空格仍会反复处理同一段文本。新增检查后只剩 9 份模型补丁通过。约束型小项目与常见算法题的题面、结构和分布不同。公开算法还可能出现在模型训练中。这个对照不能证明模型普遍强于规则。

按[冻结的 v4 协议](V4_HARNESS_PROTOCOL.md)复测，58 次回答里有 29 次通过编译，14 个程序进入 pytest，最终通过 4/22，全部通过独立补验。与函数体协议共同通过 3 题。v4 独有的 [`mergesort`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=mergesort) 把递归出口扩展到单元素列表，同一行改动就让递归收敛。但有 7 个旧协议能过的程序在 v4 上失败，不能声称行级协议普遍更好。

**一个真正的排序反例**　在 `find_first_in_sorted` 中，搜索上界初值是数组长度，循环要在上下界相等时退出。v2 第二轮通过。v3 每轮都生成同一份正确补丁，但分别排在第 9、10、10 位。循环和分支都被 3 个失败用例与 4 个通过用例执行过，覆盖信息无法区分它们。与旧 15 题形成对照，下一步需要分开衡量正确候选的覆盖程度和排序损失。[原始排名与资源限制复核](../backend/benchmark/experiments/transfer_probes.json)

<a id="harness-v4"></a>

### 八、7B 模型的输出协议与反馈

**45 秒口述稿**

> 我在同一台机器上，用同一份 Qwen2.5-Coder 7B 权重测试了四种修复协议。旧的函数体协议有 55 次回答被归为 invalid。我重放转换器才发现，55 次全是模型多包了一层同名定义。我把输出缩小到一两段行编辑，由程序找原文、检查缩进和导入，再把回归断言与实测值带回下一轮。90 份回答里可编译的从 26 份增到 34 份，但仍是 0/30。去重后只有 19 份补丁。最能说明问题的是分页案例，两条失败断言都修好了，却把原来正确的补页逻辑改坏了。

#### Q37 · 怎么证明没有偷偷多采样或按题调参？

我先发布[协议标签](https://github.com/eason20050822/repopilot-coding-agent/tree/v4-harness-protocol)，把提示、JSON Schema、清洗器、预算、验收和上游文件摘要一起封存。推理时每个请求先占位再发送，回执落盘后才解析。空回答、语法错误和重复补丁都占一轮，安全审阅绑定补丁完整摘要。成功即停，两个题组全部结束后才跑追加验收。原先的确定性 v3 在首次盲测修通 3/30，模型用的题已经公布，两个结果必须分开讲。

**现场证据**　打开[协议引擎](../backend/engine/v4/protocol.mjs)，模型只收到题面、生产源码、原始失败诊断和本项目之前的失败记录。再看[原始回执](../backend/benchmark/experiments/v4_harness.json)中的请求、原答、清洗、补丁、用量和计时。离线核对能发现缺题、改分和超预算，但日志本身不能独立证明推理的物理来源。

#### Q38 · 34 次编译通过，到底改进了什么？

打开[四协议漏斗](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4)。直接 Diff、单函数、函数体与行级协议依次有 3、1、26、34 次应用并编译通过，每组 90 份回答。函数体到行级协议的可编译率从 28.9% 升到 37.8%，增加 **8.9 个百分点**。两组都只有 16 个项目进入 pytest，交集仅 7 题。v4 有 15 份重复补丁，25 次测试引入回归。这些指标分别衡量编辑能否执行、探索了多少不同的修改、是否保住旧行为，不能互相代替。

**现场点两题**

1. [051 分页](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4&case=051)把补空白限制在页数不足四页的情况。完整页册通过了，仍需要补齐内页的旧用例却失败了。三轮都回滚了同一个补丁。只跑最初失败项会造成假阳性。
2. [060 通知设置](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4&case=060)第二轮把真值过滤改成排除空值，可以关掉邮件了，没有破坏旧用例。显式清空页脚和只更新嵌套计划仍然失败。第三轮收到了压缩反馈，却重复了同一份补丁。看得到反馈和能据此纠错是两个环节。

#### Q39 · 清洗器会毁掉模型原来写对的代码吗？

在 [064 库存转移](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4&case=064)展开第一轮原答。模型把条件和抛错写成两段，分别缩进 8 格和 12 格。程序按两处原语句各自的缩进对齐，都变成 8 格，导致条件没有子句。事后只做语法对照，发现 064、066、070 的第一轮都存在原缩进可编译、清洗后编译失败的现象。没有把未测试的版本补计成成功。

下次实验可以先用与评测集无关的合成代码测试相邻编辑的缩进，再单独冻结输出格式、反馈或预检中的一个改动。用新项目比较首轮、重试和独立验收。本轮同时改变了生产代码上下文和编辑协议，无法把差异单独归功于压缩反馈。

**复算入口**　`python -m backend.benchmark.v4_history` 重放旧转换器，`python -m backend.benchmark.model_report --check` 重新核对四组漏斗。[从归档执行相同补丁](LOCAL_MODEL_RESULTS.md#用真实-pytest-再跑相同补丁)需要可信环境和事先审阅。

## 两分钟复算 v3

在仓库根目录用 PowerShell 执行。只需标准库。从逐轮记录复算分组通过题、提案和回归，再核对每个组件的得失题。脚本不读取汇总的 `metrics`。

```powershell
@'
import json
from pathlib import Path
root = Path("backend/benchmark/experiments")
data = json.loads((root / "v3.json").read_bytes())
controls = json.loads((root / "controls.json").read_bytes())["experiment"]
for k in ("solver_sha256", "blind_sha256", "source_sha256"):
    assert data[k] == controls[k]

def winners(rows):
    return {i for i, row in rows.items()
            if any(a["passed"] for a in row["attempts"][:3])}

for version, experiment in data["versions"].items():
    full = {i: s["RepoPilot-Full"] for i, s in experiment["runs"].items()}
    solved = winners(full)
    for split, ids in data["splits"].items():
        attempts = [full[i]["attempts"] for i in ids]
        first = sum(bool(a) and a[0]["passed"] for a in attempts)
        regressed = sum(any(t["regressions"] for t in a) for a in attempts)
        print(version, split, len(ids), "first", first, "passed", len(solved.intersection(ids)),
              "proposed", sum(map(len, attempts)), "regressed", regressed)
    if version == "v3":
        reference = solved
        print("v3 blind", sorted(reference.intersection(data["splits"]["blind"])))

for name, experiment in controls["arms"].items():
    solved = winners(experiment["runs"])
    print(name, "lost", sorted(reference - solved), "gained", sorted(solved - reference))
'@ | python -
```

用 `python -m backend.benchmark.run_swe_eval --version v3 --check` 重新执行 v3 的 210 组修复。全部 630 次、输入变体、组件对照与补充验收参见[实跑命令](V3_REPORT.md#执行账目与复现)。

## 附录 · 复算 Q20–Q23 的历史 40 题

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
python -m backend.benchmark.run_swe_eval --version both --check
python -m backend.benchmark.controls --check
```

从源码追踪一次运行，参见[架构与代码走读](ARCHITECTURE_AND_WALKTHROUGH.md)。
