# RepoPilot 源码导读 · 满载包裹为什么多付了运费

两个包裹连包装恰好重 2,000 克。铁路报价 640 分，航空报价 960 分。程序选了航空。为什么只改一个等号，系统还要读两个模块、跑两次测试？

从 [001 的问题描述](../backend/benchmark/repos/001_freight_fit/case.json) 出发，沿着下面的顺序读一遍，就能自己回答这个问题。

1. **先看现象**。打开[修复工作台的 001 回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=001)，选择「回放修复」。看左侧故障符号、中间的一行变化和右侧测试结果。手机上三块内容纵向排列。
2. **再跑一次**。在自己的机器上用下一节的命令复现。基线指没有应用任何补丁时测出的结果。
3. **最后读源码**。先看 [run_repair](../backend/graph/runner.py) 如何安排步骤，再看 [apply_and_verify](../backend/graph/nodes.py) 怎样决定一次修改能否保留。最后用第 021 题看两次失败后的重试。

> 公开页面播放仓库中已保存的运行记录。点击批准只会推进回放进度。要亲自创建临时目录、修改代码、启动 pytest，请连接本机服务或直接调用 Python。修复成功会交付一份可审查的补丁，原项目保持原样。

## 1. 用一条命令启动，再用十几行代码重跑

在仓库根目录打开 PowerShell。准备 Python 3.10+、Node.js 22.12+ 和 npm。第一次安装依赖需要联网，之后可以用 `-Offline` 禁止自动安装。启动入口是 [start_local.ps1](../start_local.ps1)，实际的依赖检查和进程管理在 [scripts/start_local.py](../scripts/start_local.py)。

```powershell
.\start_local.ps1
```

打开 [本机工作台](http://127.0.0.1:5173/)。在右上角的连接设置中检测服务，选「本地规则引擎」，再选 001，打开「人工审批」，点击「运行修复」。先检查红色删除行和绿色新增行，再批准这轮验证。拒绝后，本轮补丁不会被应用。关闭终端中的服务可按 `Ctrl+C`。

只想研究后端时，在第二个 PowerShell 窗口执行下面的代码。显式指定 `v1` 可以固定本章示例使用的算法。命令直接调用修复函数，不依赖正在运行的网页或 HTTP 服务。

```powershell
@'
from backend.graph.runner import run_repair
from backend.graph.types import RunRequest

events = []
request = RunRequest(case_id="001", version="v1", engine="local", runner="langgraph")
report = run_repair(request, emit=events.append)
for event in events:
    if event.kind == "info":
        print(event.attempt, event.node, event.message)
print(report.status, report.runner)
print(report.diff)
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

观察三处输出。第 0 轮有 5 项通过、2 项失败。第 1 轮找到 `tariffs.py:Offer.accepts`，应用补丁后 7 项通过。结尾的 `passed langgraph` 表示这次由 LangGraph 执行且满足验收条件。

### 先沿业务调用链找原因

| 按顺序读 | 可以自己算出的结果 |
| --- | --- |
| [test_freight.py](../backend/benchmark/repos/001_freight_fit/test_freight.py) 中的 `test_full_box_uses_the_economy_rate` | 第一个包裹的内容物 950 克、包装 50 克，再加第二个包裹 1,000 克，合计 2,000 克。测试期望 `rail`。 |
| [freight.py](../backend/benchmark/repos/001_freight_fit/freight.py) 中的 `book_freight` | 先求所有包裹的毛重，再把候选报价、配送区和重量交给 `cheapest`。 |
| [tariffs.py](../backend/benchmark/repos/001_freight_fit/tariffs.py) 中的 `cheapest` | 先调用 `Offer.accepts` 过滤，再在剩下的报价中选最低价。铁路方案在过滤时已被排除。 |
| 同文件的 `Offer.accepts` | 区域匹配后，原条件 `2000 < 2000` 为假。将上限改为包含等号，铁路方案才能参加比价。 |

第二个失败用例传入 5,000 克，正好碰到航空上限，原实现会找不到任何可用方案。两个症状指向同一个条件。原来通过的 2,001 克换档、5,001 克超重、错误区域和负重量等测试也要继续通过。

## 2. 在哪里停下来观察每一个决定

[graph/types.py](../backend/graph/types.py) 用 Pydantic 定义请求和可序列化的结果。`RunRequest` 规定题号与本地路径二选一，`Event` 是一条进度记录，`Attempt` 保存一轮补丁与验证，`Report` 汇总最终状态。第一次调试建议在 [graph/nodes.py](../backend/graph/nodes.py) 打下表中的断点。

| 函数 | 在调试器里查看 | 要回答的问题 |
| --- | --- | --- |
| `index_repo` | `index.symbols`、`index.calls` | 两个业务模块中有哪些定义与静态调用？ |
| `reproduce_bug` | `result.failed`、`result.passed` | 究竟哪几个测试失败？后续需要保护哪些测试？ |
| `localize` | `ctx.text` | 送给候选生成器的代码有多少？ |
| `generate_diff` | `proposal.target`、`proposal.diff` | 提议修改哪个函数，具体改了哪一行？ |
| `apply_and_verify` | `attempt.regressions`、`receipt.paths` | 有没有丢失以前通过的测试？能否撤销？ |
| `self_heal_reflect` | `ev.query`、`last.reflection` | 失败信息将如何影响下一次检索？用 021 触发。 |

### 状态图的分支

图中的方框对应 [runner.py](../backend/graph/runner.py) 的 `STEPS` 和节点函数。图中省略了每个节点入口共有的取消检查。节点返回 `status` 后，路由统一跳到最终报告。

```mermaid
flowchart TD
    S([开始]) --> I[INDEX_REPO]
    I --> B[REPRODUCE_BUG]
    B -->|复现失败| L[LOCALIZE]
    B -->|基线全绿或无有效失败| F[FINAL_REPORT]
    L --> P[PLAN_PATCH]
    P -->|没有新候选| F
    P --> G[GENERATE_DIFF]
    G -->|模型请求失败| F
    G --> H[HITL_APPROVAL]
    H -->|拒绝或审批超时| F
    H -->|批准或自动验证| V[APPLY_AND_VERIFY]
    V -->|通过或单轮策略结束| F
    V -->|完整策略验证失败| R[SELF_HEAL_REFLECT]
    R -->|仍有预算| L
    R -->|到达上限| F
    F --> E([结束])
```

**状态怎样更新？** `State` 是节点之间传递的字典。譬如复现节点返回 `{"baseline": result}`，下游通过 `state["baseline"]` 取到它。`Runtime` 持有本次任务的临时目录、回调函数和计时器。调用者负责创建和释放这些资源，网页只收到事件里挑出来的信息。

**怎样比较两种运行器？** 把示例中的 `runner="langgraph"` 改为 `runner="python"`。前者通过 `StateGraph` 的条件边调度，后者用循环合并节点返回值，二者共用 `_invoke`、`_route` 和相同的节点。`runner="auto"` 优先导入 LangGraph，导入失败时可用 Python 调度。执行过程中抛出的异常不会触发另一套运行器重新调用模型或重复测试。

**什么时候停止？** `clean` 表示原始测试已绿，`passed` 表示候选通过验证。无新候选或用完预算得到 `failed`。审批未获通过、主动取消、运行环境出错分别记作 `rejected`、`cancelled`、`error`。完整策略默认最多 3 次，可用 `max_attempts` 在 1 到 5 之间设置。单轮策略只试 1 次。

## 3. 从一段报错缩小到几段代码

AST 是抽象语法树。Python 的 `ast.parse` 可以把 `weight < self.limit_grams` 解析成比较表达式，分别识别左边的变量、比较符和右边的属性。这个阶段只读代码，不导入目标业务模块。

| 文件 | 关键步骤 |
| --- | --- |
| [indexer/analysis.py](../backend/indexer/analysis.py) | `Module` 扫描类、函数、参数和导入别名，记录作用域里的名字。`link` 在读完各模块后解析跨文件引用。`Symbol` 保存路径、限定名、签名和起止行号。 |
| [indexer/index.py](../backend/indexer/index.py) | `RepoIndex.build` 建立快照。`repo_map` 在字符预算内输出文件、签名与调用摘要。`as_dict` 生成前端使用的图。`refs` 查引用位置，`slice` 按从 1 开始、包含首尾的行号读代码。 |
| [indexer/ranking.py](../backend/indexer/ranking.py) | 将每个符号看成一篇小文档，按路径、名字和函数体中的词计算相关性，再给精确名字和直接相邻的调用者或被调用者加分。 |
| [engine/context.py](../backend/engine/context.py) | `select_context` 从排序结果选出可编辑的生产代码片段，拼成 `Context.text`。紧凑符号表与实际代码片段都计入上下文估算。 |

**BM25 为什么有用？** 出现在少数函数里的 `freight` 通常比到处都有的 `return` 更能定位问题。BM25 给稀有词更高的权重，重复命中带来的增益逐渐变小，同时考虑函数长短。v1 对精确匹配的符号名加 8 分，再取直接相邻符号原始分数的最大值乘 0.30 作为奖励。只传播一次，避免循环调用反复放大分数。

下面可以直接查看原始索引和实际检索片段的区别。

```powershell
@'
from backend.benchmark.catalog import lookup
from backend.engine.context import select_context
from backend.indexer import RepoIndex

case, path = lookup("001")
index = RepoIndex.build(path)
print(index.repo_map())
ctx = select_context(index, case.issue, "RepoPilot-Full", "v1")
print([s.key for s in ctx.snippets])
print(ctx.text)
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

001 的 v1 查询会选出 `book_freight`、`cheapest` 和 `Offer.accepts`。完整索引还记录了测试文件，方便查看调用方。v1 先对整个索引排序，再把测试符号排除在候选片段之外，因此测试文件能间接影响排序。静态分析也可能漏掉运行时才确定的调用，例如插件动态绑定。图上缺一条边时，仍要回到源码核对。

## 4. 生成候选，检查补丁，再跑测试

### 两种生成方式共享一次验收

- **本地引擎**。在 [operators.py](../backend/engine/operators.py) 找到 `expression_edits`，看它如何给比较边界、切片端点和默认值等表达式生成候选。[local.py](../backend/engine/local.py) 按得分和片段排名选择尚未试过的修改。`_splice` 结合行号、缩进和 UTF-8 字节偏移拼接局部文本，避免中文前缀造成列错位。未覆盖的语义问题可能没有合适候选。
- **远程引擎**。在 [.env.example](../.env.example) 查看服务端配置项。[config.py](../backend/config.py) 校验端点，[remote.py](../backend/engine/remote.py) 把问题、代码片段与上一轮反馈发到所配端点的 `/chat/completions`，取回模型提议的统一差异文本。`engine="local"` 固定本地，`engine="remote"` 要求配置密钥，`engine="auto"` 按是否存在密钥选择。远程请求失败会给出错误，便于区分模型故障和补丁失败。

远程调用前先确认你有权将这些代码发给该端点。人工审批发生在补丁生成之后，只控制是否继续应用补丁。服务端配置的密钥不需要填写到浏览器里。兼容性测试使用 [MockTransport 构造响应](../tests/test_models.py)，具体厂商是否支持当前请求字段仍需按实际端点验证。

### 怎样读一段 Unified Diff

下面把 001 的上下文缩短到 `Offer.accepts` 方法，保留了可匹配的原文。第一个 `11,4` 表示从旧文件第 11 行起读 4 行，第二个表示新文件中对应的行段。行首空格表示上下文，减号表示删除，加号表示新增。

```diff
--- a/tariffs.py
+++ b/tariffs.py
@@ -11,4 +11,4 @@
     def accepts(self, zone: str, weight: int) -> bool:
         if zone != self.zone:
             return False
-        return weight < self.limit_grams
+        return weight <= self.limit_grams
```

[patch.py](../backend/sandbox/patch.py) 有四层检查。可以配合 [test_patch.py](../tests/test_patch.py) 逐个跟踪。

1. `_parse` 和 `_target` 限制路径、文件类型、大小和差异格式。仅修改已有的 Python 源文件，拒绝测试文件、路径逃逸、链接、重命名和整文件替换。
2. `_rewrite` 用上下文行加删除行寻找唯一原文。行号允许漂移，但原文缺失或有两处相同锚点都会被拒绝。它还处理 CRLF、UTF-8 BOM 和文件末尾无换行。
3. `_commit` 先预检全部文件，写入前再比对快照，使用同目录临时文件与 `os.replace` 逐个替换。中途出错会尝试按逆序恢复。单文件替换具有原子性，多文件操作依靠补偿回滚，进程崩溃时没有跨文件事务保证。
4. `apply_diff` 返回内存回执 `Receipt`。验证失败时，`apply_and_verify` 在 `finally` 中调用 `rollback()`。如果文件在补丁之后又被改动，回滚会拒绝覆盖后来的工作。

### 两份临时副本分别保护什么

```text
原项目
└── 任务副本 A       只在这里应用补丁和回滚
    ├── 测试副本 B0  从原始 A 创建，用来测基线
    ├── 测试副本 B1  从第一轮打过补丁的 A 创建
    └── 测试副本 B2  第一轮撤销并应用新补丁后，重新复制 A
```

[workspace.py](../backend/sandbox/workspace.py) 管理副本，默认限制 5,000 个条目和 64 MiB，排除 `.git`、`.env`、虚拟环境等内容。每次验证使用独立的临时目录，图中表示复制关系。测试写出的缓存随当次副本一并清理。

[runner.py](../backend/sandbox/runner.py) 启动固定的 Python 子进程，剥离常规宿主环境变量，禁用 pytest 插件自动发现，并在超时时终止进程树。[_worker.py](../backend/sandbox/_worker.py) 调用 pytest，用钩子记录每个测试的 `nodeid` 和结果。`nodeid` 是测试的完整标识，例如 `test_freight.py::test_largest_supported_load`。控制台文本用于阅读和反思，通过与否以结构化记录和退出码共同判断。

> **使用范围**。只在本机运行你信任的项目和补丁。Python 审计钩子能拦截常见的目录外写入、子进程与网络操作，不能提供操作系统级隔离，也不能防止所有越界读取、原生扩展操作或资源耗尽。仓库自带的测试和 `conftest.py` 都可能执行代码。处理陌生代码需要另行隔离主机文件、网络和资源。

### 从失败学到什么

[021 的站台时段](../backend/benchmark/repos/021_platform_board/platform_slots.py) 能说明为什么要检查所有原有测试。将最初代码里的题号换成 `"021"` 并保留 `version="v1"`。期望时段是左闭右开区间，列车从开始时刻可见，在结束时刻立即消失。

| 轮次 | 候选改到了哪里 | [test_board.py](../backend/benchmark/repos/021_platform_board/test_board.py) 给出的证据 |
| --- | --- | --- |
| 1 | 构造时的时段合法性检查 | 原先通过的 `test_invalid_slot` 失败。撤销。 |
| 2 | 可见性判断的起点 | `test_visible_from_first_minute` 失败。撤销。 |
| 3 | 可见性判断的终点 | 把 `instant > self.end` 改为 `instant >= self.end`，保留原有通过项，交接时不再同时显示两班车。 |

检验回归时，计算 `set(base.passed) - set(result.passed)`。一个原本通过的测试即使变成跳过或消失，也会留在这个差集中。还要检查进程正常退出、确有通过项、无超时、无失败，并确认原先失败的具体测试已转为通过。

[feedback.py](../backend/engine/feedback.py) 的 `analyze` 将失败测试名、业务源码栈帧和错误摘要提炼为新线索。v1 将查询线索加回检索，并通过已尝试的 Diff 集合避免重复选择。重试会回到 `LOCALIZE`，沿用基线。它无需把错误补丁叠加在下一轮代码上。

## 5. 从点击「运行修复」追到历史记录

前面的 Python 示例把事件放进内存列表。走 HTTP 时，[main.py](../backend/main.py) 提供接口，[service.py](../backend/service.py) 管理任务与人工决策，[history.py](../backend/history.py) 写 SQLite。图节点依旧使用同一个 `run_repair`。

在本机服务启动后，用另一个 PowerShell 窗口跑一次不需人工审批的 001。`curl.exe -N` 会边收到数据边显示。最后一行命令只取任务状态。

```powershell
$base = 'http://127.0.0.1:8765/api/runs'
$body = '{"case_id":"001","version":"v1","engine":"local","hitl":false}'
$task = Invoke-RestMethod -Method Post -Uri $base -ContentType 'application/json' -Body $body
$runUrl = "$base/$($task.id)"
curl.exe -N "$runUrl/events"
(Invoke-RestMethod -Uri $runUrl).status
```

| 接口 | 可以观察到什么 |
| --- | --- |
| `GET /api/health`、`GET /api/cases` | 确认模型配置状态及可选题目。健康检查不返回密钥。 |
| `POST /api/runs` | 接受后返回 HTTP 202 和任务 `id`。线程池容量用满时返回 429。 |
| `GET /api/runs/{id}/events` | SSE 即服务端发送事件。服务器持续返回序号和 JSON 数据，末尾用 `done` 事件通知浏览器关闭连接。 |
| `POST /api/runs/{id}/decision` | 仅在等待审批时发送，例如 `{"attempt":1,"approved":true}`。旧轮次或重复审批会被拒绝并返回 409。 |
| `POST /api/runs/{id}/cancel` | 发出取消信号，唤醒等待审批的线程。当前已经启动的操作可能先结束，后续节点入口再检查取消信号。 |
| `GET /api/runs`、`GET /api/runs/{id}` | 查看最近任务、终态报告、各轮差异及审批结果。 |

**人工审批怎样暂停？** HITL 是 Human-in-the-loop 的缩写，表示在执行过程中由人决定是否继续。每个运行任务拥有一个 `Control`。工作线程在 `Condition` 上等待同一轮的决定，默认最多 600 秒。等待会占用线程池名额，HTTP 事件循环仍可接收审批。浏览器断线时服务端任务继续运行，超时后记录 `timeout`，不会自动批准。

**为什么能断线重连？** 默认数据库 `.local/audit.sqlite3` 里，`runs` 保存任务，`events` 用 `(run_id, seq)` 标识事件，`patches` 用 `(run_id, attempt)` 标识候选。客户端传入 `Last-Event-ID` 请求头或 `?after=40`，服务端只返回大于两者较大值的序号。前端也会丢弃已处理的旧事件。

这里持久化的是历史记录，活动工作区和审批条件驻留在单个服务进程。服务重启时 `History.recover` 把遗留的运行中和等待中任务标为错误。请以单进程方式运行本地服务。数据库可能保留源码片段和日志，按项目源代码的敏感级别保管。

**怎样换成本地项目？** 把可信项目的完整绝对路径填入根目录 `.env` 的 `REPOPILOT_TRUSTED_REPOS`，多项用分号分隔。重启服务，在本机模式的项目选择框切到「本地路径」，填写同一路径及问题描述。路径按目录精确匹配。请确保所需依赖已安装在运行后端的 Python 环境中，并注意插件自动加载和项目的 pytest 配置受到限制。

## 6. 用 MCP 单独操作代码工具

MCP 即模型上下文协议，客户端可以发现工具和参数，再用 JSON-RPC 调用。修复图直接复用索引、补丁和测试模块。MCP 服务把这些能力开放给外部客户端，拥有自己的一份临时工作区。工作台上刚修好的任务不会自动改变 MCP 服务里的文件。

- [registry.py](../backend/mcp_server/registry.py) 用 FastMCP 注册工具，`list_tools` 和 `call_tool` 负责发现与调用。它还校验多余参数，在内存中保留近期调用的状态和耗时。
- [schema.py](../backend/mcp_server/schema.py) 定义结构化返回值，包括题号 `case_id` 和修订号 `revision`。
- [session.py](../backend/mcp_server/session.py) 用 `Scratch` 持有副本、原始快照和互斥锁。每次成功应用补丁都会更新索引并增加修订号。工具调用相互独立，但同一服务实例共享这份副本，直到实例关闭。适合单个可信客户端。
- [__main__.py](../backend/mcp_server/__main__.py) 提供标准输入输出传输。让 MCP 客户端在仓库根目录启动 `python -m backend.mcp_server --case 001`。本机 FastAPI 也提供 Streamable HTTP 地址 `http://127.0.0.1:8765/mcp/`，默认题号由 `REPOPILOT_MCP_CASE` 指定。

| 按照这个顺序试用 | 参数与返回 |
| --- | --- |
| `get_repo_map` | 传入 `max_chars`，查看符号摘要、文件列表和当前修订号。 |
| `read_code_slice` | 传入 `tariffs.py` 和起止行 11、14，确认目标条件。 |
| `search_symbol_refs` | 用 `book_freight` 查看定义、导入和调用位置。 |
| `run_pytest_sandbox` | 使用读取到的 `expected_revision` 运行基线，检查通过与失败的测试标识。 |
| `apply_unified_diff` | 传入已审查的 `diff` 和同一 `expected_revision`。应用后进行语法检查并重建索引。 |
| `git_diff_summary` | 统计与初始快照相比的增删行。最后用新修订号再次调用 `run_pytest_sandbox`。 |

HTTP 客户端先发送 `initialize`，再发送 `notifications/initialized`，执行 `tools/list` 获取参数定义。下面是完成握手后一次 `tools/call` 的请求体。客户端的 `Accept` 头应同时接受 `application/json` 与 `text/event-stream`。

```json
{
  "jsonrpc": "2.0",
  "id": 3,
  "method": "tools/call",
  "params": {
    "name": "read_code_slice",
    "arguments": {"path": "tariffs.py", "start": 11, "end": 14}
  }
}
```

检查回复中的 `result.isError` 和 `result.structuredContent`。修订号过期时，重新读取当前内容并重新审查补丁。MCP 工具把补丁应用和 pytest 验证拆成两次显式调用。调用方负责处理测试失败，图里的自动重试不会在此处自行触发。完整的握手、基线、补丁、复验和过期修订拒绝可运行 [test_mcp.py](../tests/test_mcp.py) 中的集成测试。

## 7. 浏览器里的四个视图

先打开 [frontend/src/main.tsx](../frontend/src/main.tsx)，它把 React 应用挂载到 [index.html](../frontend/index.html)。[App.tsx](../frontend/src/App.tsx) 根据地址的 `#/repair`、`#/graph`、`#/eval` 或 `#/tools` 切换页面。[vite.config.ts](../frontend/vite.config.ts) 使用相对资源路径，支持部署在 GitHub Pages 的仓库子目录。

| 想追踪的交互 | 建议阅读的源码 |
| --- | --- |
| 选题、连接本机、查看历史 | [Dialogs.tsx](../frontend/src/Dialogs.tsx) 管理弹窗，[api.ts](../frontend/src/api.ts) 封装请求与补丁下载。 |
| 回放与实时数据怎样互换 | [types.ts](../frontend/src/types.ts) 声明事件类型，[useRun.ts](../frontend/src/useRun.ts) 用定时器重放 [001.json](../frontend/public/data/runs/001.json)，或通过 `EventSource` 追加本机事件。倍速只改变展示节奏。 |
| 同时切换节点、代码树、补丁和终端 | [Repair.tsx](../frontend/src/Repair.tsx) 选择轮次，[Explorer.tsx](../frontend/src/Explorer.tsx) 展示文件与符号，[Terminal.tsx](../frontend/src/Terminal.tsx) 按轮次筛选 pytest 输出和反思。 |
| 红绿两列怎样逐行对齐 | [diff.ts](../frontend/src/diff.ts) 解析文件头、差异块和行号，[DiffView.tsx](../frontend/src/DiffView.tsx) 呈现并排或统一视图。真正的补丁校验在 Python 端。 |
| 从函数跳到调用方 | [GraphView.tsx](../frontend/src/GraphView.tsx) 读取 `files`、`symbols`、`calls` 和 `imports`，可查找符号、切换节点、查看签名及所属文件。 |
| 比较策略及失败轮次 | [evaluation.ts](../frontend/src/evaluation.ts) 定义指标类型，[EvalView.tsx](../frontend/src/EvalView.tsx) 用 Recharts 展示结果。点某题可核对失败测试和候选补丁。 |
| 检查工具协议与拒绝记录 | [ToolsView.tsx](../frontend/src/ToolsView.tsx) 展示 [实测调用样例](../frontend/public/data/tools.json)。本机模式可以调用只读工具，读取 `/api/tools` 的工具清单和审计记录。 |

调整配色和通用样式先看 [global.css](../frontend/src/global.css)，调整工作台分栏和手机布局看 [repair.css](../frontend/src/repair.css)。其他视图使用与组件同名的 CSS 文件。

## 8. 读懂项目测试和修复评测

项目本身的测试放在 [tests](../tests)。题库里的每个 Python 工程则专门保留可复现的缺陷。两类测试的预期不同。运行下列命令时，第一条检查项目功能，第二条在独立目录保存一份新评测，避免覆盖已提交的报告。

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m backend.benchmark.run_swe_eval --version v1 --output .local/walkthrough
```

- [catalog.py](../backend/benchmark/catalog.py) 按题号加载 `case.json`。清单只有题号、类别、标题和问题描述。具体正确行为由各题真实的 pytest 测试约束。
- [run_swe_eval.py](../backend/benchmark/run_swe_eval.py) 为每组题目与策略启动独立运行，固定本地引擎和 LangGraph，检查原始题库指纹及不同策略的基线一致性。单文件组按文本挑一个文件，单轮 AST 组检索符号，两组均只尝试一次。完整组可使用验证反馈。
- [metrics.py](../backend/benchmark/metrics.py) 从逐轮记录计算指标。Pass@1 与 Pass@3 分别按首次和最多三次内通过的题目计数。检查 `regressions` 时包含回滚前的误改。上下文量用统一分词近似估算，不能直接换算成厂商账单。
- [report.py](../backend/benchmark/report.py) 将结果写成可读表格。[results.json](../backend/benchmark/results.json) 保留逐题证据，[评测报告](SWE_BENCH_REPORT.md) 提供汇总与口径。[export_tools.py](../backend/benchmark/export_tools.py) 单独录制 MCP 调用示例。

### 最后动手查三个问题

1. **界面显示成功，为什么源文件还在报错？** 检查 `Report.diff` 以及工作台的下载按钮。任务结束后临时副本被清理，实际交付物是补丁。要合入自己的项目，先在版本控制中审查差异并另行验证。
2. **如何确认失败不会污染下一轮？** 读 [test_graph.py](../tests/test_graph.py) 的 `test_real_drivers_agree_after_regressions_and_repeated_review`。它核对两种运行器的三次审批、前两轮回滚以及原始源码字节是否保持一致。
3. **如何查明重连时从哪里继续？** 对照 [test_api.py](../tests/test_api.py) 的事件流测试、[test_service.py](../tests/test_service.py) 的审批竞争测试和 [history.py](../backend/history.py) 的 `read`。给同一任务记录最后处理的 `seq`，再以它作为 `after` 参数，确认首条新事件序号更大。
