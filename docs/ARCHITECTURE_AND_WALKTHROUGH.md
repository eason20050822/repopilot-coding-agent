# RepoPilot 源码导读 · 满载包裹为什么多付了运费

两个包裹连包装恰好重 2,000 克。铁路报价 640 分，航空报价 960 分。程序选了航空。为什么只改一个等号，系统还要读两个模块、跑两次测试？

从 [001 的问题描述](../backend/benchmark/repos/001_freight_fit/case.json) 出发，指定 **v2、本地规则引擎、RepoPilot-Full** 走一次完整流程。用 021 追踪回滚，再看 034 和 054 的候选组合。当前默认是 v3，入门例子显式选择 v2，方便先看一次就能成功的流程。

1. 打开 [001 的 v2 回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=001&version=v2)，点「回放修复」。先看「问题描述」，再找代码树中 `Offer` 下面的 `accepts`、补丁里的一处比较符变化和验证终端里的测试结果。
2. 在本机用下一节的命令复现。第一次在原始代码副本上测得的结果叫**基线**。第二次在打过补丁的副本上运行相同测试。比较两次通过的测试名称，才能知道改动是否破坏了旧行为。
3. 先读 [run_repair](../backend/graph/runner.py) 如何安排步骤，再看 [apply_and_verify](../backend/graph/nodes.py) 怎样决定一次修改能否保留。第 4 节有 021 逐轮复盘，第 8 节可以查到 70 个自建工程的分组结果。

> 公开页面播放仓库中已保存的运行记录。点击批准只会推进回放进度。要亲自创建临时目录、修改代码、启动 pytest，请连接本机服务或直接调用 Python。修复成功会交付一份可审查的补丁，原项目保持原样。

## 1. 从工作台、命令行或 Python 运行 001

在仓库根目录打开 PowerShell。准备 Python 3.10+、Node.js 22.12+ 和 npm。第一次安装依赖需要联网，之后可以用 `-Offline` 禁止自动安装。启动入口是 [start_local.ps1](../start_local.ps1)，实际的依赖检查和进程管理在 [scripts/start_local.py](../scripts/start_local.py)。

```powershell
.\start_local.ps1
```

打开 [本机工作台](http://127.0.0.1:5173/#/repair?case=001&version=v2)。点右上角「离线回放」或齿轮，点「检测服务」，选「本地规则引擎」。确认左上角是 001、流程栏的版本是 v2，打开「人工审批」，点击「运行修复」。先检查红色删除行和绿色新增行，再批准这轮验证。拒绝会结束任务，本轮补丁不会应用。服务可用 `Ctrl+C` 关闭。

### 从命令行重跑

已启动服务时，另开一个 PowerShell 窗口进入仓库根目录。只需准备依赖时可先执行 `.\start_local.ps1 -InstallOnly`。下面的命令直接调用 [backend/__main__.py](../backend/__main__.py)，可以在网页和服务关闭时运行。

```powershell
.\.venv\Scripts\python.exe -m backend --list
.\.venv\Scripts\python.exe -m backend --case 001 --version v2
.\.venv\Scripts\python.exe -m backend --case 021 --version v1 --runner langgraph --review --patch review-021.patch
```

第二条指定 v2，自动验证候选。加 `--verbose` 可以查看 pytest 日志，其中可能含源码。第三条固定 v1 和 LangGraph，每一轮都要求批准。输入 `y` 继续，直接回车拒绝。只有状态为 `passed` 且有补丁时才导出文件。导出目录必须已存在，文件名须以 `.patch` 或 `.diff` 结尾，不能覆盖已有文件，也不能写入被修项目或题库。再次演示时请换新文件名或省略 `--patch`。

`--version` 选择算法版本，`--strategy` 选择如何检索和是否重试，`--runner` 选择由谁调度节点。试着在第二条命令后加 `--strategy SingleShot-AST`。001 在这个单轮策略下会返回 `failed`，退出码为 1。对比完整组首轮通过的记录，可以看到基线线索在首次提议补丁前就能影响结果。各策略的输入与预算见第 8 节。

### 在 Python 里接收每个节点的消息

把下面整段粘贴到 PowerShell。`emit=events.append` 会把过程事件逐条存入列表，方便与网页上的节点逐项对照。

```powershell
@'
from backend.graph.runner import run_repair
from backend.graph.types import RunRequest

events = []
request = RunRequest(case_id="001", version="v2", engine="local", runner="langgraph")
report = run_repair(request, emit=events.append)
for event in events:
    if event.kind == "info":
        print(event.attempt, event.node, event.message, event.data.get("target", ""))
print(report.status, report.runner)
print(report.diff)
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

第 0 轮有 5 项通过、2 项失败。第 1 轮的 `LOCALIZE` 列出 3 个函数，`PLAN_PATCH` 选中 `tariffs.py:Offer.accepts`。应用补丁后 7 项通过。`passed langgraph` 表示这次由 LangGraph 执行且满足验收条件。

**复现初版 001** 时打开 [001 的 v1 回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=001&version=v1)，或者把示例中的 `version="v2"` 改成 `version="v1"` 再跑一次。初版同样首轮把 5 项通过、2 项失败改为 7 项通过。注意两版选出的函数顺序不同，第 3 节会解释原因。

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
    B -->|复现出失败用例| L[LOCALIZE]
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

**状态怎样更新？** `State` 是节点之间传递的字典。节点只返回需要更新的键。例如完整 v2 复现故障后，返回 `{"baseline": result, "evidence": clue.query}`。下游拿 `state["evidence"]` 检索，用 `state["baseline"]` 核对回归。`Runtime` 持有本次任务的临时目录、回调函数和计时器。调用者负责创建和释放这些资源，网页只收到事件里挑出来的信息。

**怎样比较两种运行器？** 把示例中的 `runner="langgraph"` 改为 `runner="python"`。前者通过 `StateGraph` 的条件边调度，后者用循环合并节点返回值，二者共用 `_invoke`、`_route` 和相同的节点。`runner="auto"` 优先导入 LangGraph，导入失败时可用 Python 调度。执行过程中抛出的异常不会触发另一套运行器重新调用模型或重复测试。

**什么时候停止？** `clean` 表示原始测试已通过，`passed` 表示候选通过验证。无新候选或用完预算得到 `failed`。审批未获通过、主动取消、运行错误分别对应 `rejected`、`cancelled`、`error`。完整策略默认最多 3 次，可用 `max_attempts` 在 1 到 5 之间设置。单轮策略最多试 1 次。

## 3. 从一段报错缩小到几段代码

AST 是抽象语法树。Python 的 `ast.parse` 可以把 `weight < self.limit_grams` 解析成比较表达式，分别识别左边的变量、比较符和右边的属性。这个阶段只读代码，不导入目标业务模块。

| 文件 | 关键步骤 |
| --- | --- |
| [indexer/analysis.py](../backend/indexer/analysis.py) | `Module` 扫描类、函数、参数和导入别名，记录作用域里的名字。`link` 在读完各模块后解析跨文件引用。`Symbol` 保存路径、限定名、签名和起止行号。 |
| [indexer/index.py](../backend/indexer/index.py) | `RepoIndex.build` 建立快照。`repo_map` 在字符预算内输出文件、签名与调用摘要。`as_dict` 生成前端使用的图。`refs` 查引用位置，`slice` 按从 1 开始、包含首尾的行号读代码。 |
| [indexer/ranking.py](../backend/indexer/ranking.py) | 将每个符号看成一篇小文档，按路径、名字和函数体中的词计算相关性，再给精确名字和直接相邻的调用者或被调用者加分。 |
| [engine/context.py](../backend/engine/context.py) | `select_context` 从排序结果选出可编辑的生产代码片段，拼成 `Context.text`。紧凑符号表与实际代码片段都计入上下文估算。 |

### 如何把一行推导式连到另一个方法

在 [tariffs.py](../backend/benchmark/repos/001_freight_fit/tariffs.py) 里，`cheapest` 的参数写着 `offers: list[Offer]`，接着用 `[offer for offer in offers if offer.accepts(zone, weight)]` 过滤报价。

1. v2 读到类型注解，记下列表中的元素类型为 `Offer`。走到推导式时，把循环变量 `offer` 与该类型关联。
2. 解析 `offer.accepts(...)` 时有了可查的类型名。跨模块链接完成后，调用图多出 `cheapest → Offer.accepts`。同理，生成器中的 `p.gross_grams()` 补出 `book_freight → Parcel.gross_grams`。
3. 循环变量只在相应作用域中有意义。遇到同名变量重新赋值、元素类型不明确或运行时才决定的绑定，索引可能无法连边。打开 [test_inference.py](../tests/test_inference.py)，可以对照普通循环、`async for`、嵌套推导式与混合类型的反例。图中缺边时仍需核对源码。

### 从基线取线索，再给函数排序

完整 v2 先用 [feedback.py](../backend/engine/feedback.py) 的 `analyze` 提取失败测试名、异常类型和业务源码栈帧。栈帧指异常经过的代码位置。001 的基线里有 `freight.py:21` 和 `tariffs.py:20`。后者是抛出 `LookupError` 的地方，真正排除满载报价的判断却在第 14 行。只看最后一个报错位置就会错过这个条件。

两版在修复图里都用 `index.files` 核对栈帧。Windows 的反斜杠统一成正斜杠，只保留索引中能匹配的生产文件相对路径。测试路径、绝对路径、含 `..` 的路径和仓库外的标准库栈帧都不会给检索加分。这让 Python 安装目录的差异更难影响排序。原始 pytest 输出仍可用于排查错误。

**BM25 为什么有用？** 出现在少数函数里的 `freight` 通常比到处都有的 `return` 更能定位问题。BM25 给稀有词更高的权重，重复命中带来的增益逐渐变小，同时考虑函数长短。两版对精确匹配的符号名都加 8 分。相邻节点只传播一次原始得分，取单条边的最大奖励，避免循环调用反复放大分数。

| 观察点 | v1 | v2 |
| --- | --- | --- |
| 哪些符号参与定位排序 | 全索引排序后再剔除测试文件和类定义，测试会间接影响词频和邻居分数 | 先过滤测试文件和类定义，再计算词频与平均长度。只有两端都参与排序的调用边才能传分 |
| 完整组的首次查询 | 问题描述 | 问题描述加基线线索。按栈帧逆序，命中函数行号范围的加分为 `18 / (深度 + 1)`，最后一帧深度为 0 |
| 邻居权重 | 两个方向均为 0.30 | 调用者向被调用者传 0.52，反向传 0.19。`__init__`、`__post_init__`、`__repr__` 的初始分数先乘 0.35 |

工作台的完整索引仍能显示测试调用方。定位时，`production` 按目录名和文件名识别测试代码，例如 `tests/`、`test_*.py`、`*_test.py` 和 `conftest.py`。验收测试的失败名称可以作为线索，测试正文不会随这些片段交给补丁生成器。自定义测试命名需额外核查。

### 用同一个 001 比较两版上下文

这段代码从已保存的轨迹中取出基线线索，再用本机源码重新构建索引、执行检索。注意把版本同时传给 `build` 和 `select_context`，否则会混用两版调用图与排序。

```powershell
@'
import json
from pathlib import Path
from backend.benchmark.catalog import lookup
from backend.engine.context import select_context
from backend.indexer import RepoIndex

case, path = lookup("001")
for version, folder in (("v2", "runs"), ("v1", "runs-v1")):
    replay = json.loads((Path("frontend/public/data") / folder / "001.json").read_bytes())
    clue = next((e["data"]["evidence"] for e in replay["events"]
                 if e["node"] == "REPRODUCE_BUG" and "evidence" in e["data"]), "")
    index = RepoIndex.build(path, version=version)
    ctx = select_context(index, case.issue, "RepoPilot-Full", version, clue)
    print(version, [s.key for s in ctx.snippets], ctx.tokens, ctx.full_tokens)
    print(ctx.repo_map)
'@ | .\.venv\Scripts\python.exe -X utf8 -
```

v2 依次选出 `cheapest`、`book_freight`、`Offer.accepts`，输出 `211 302`。v1 的前两项顺序相反，输出 `220 302`。第一个数字是本轮送入生成器的代码上下文估算量，第二个数字是索引中全部生产代码的估算量。将 `print(ctx.repo_map)` 改成 `print(ctx.text)` 能看见传入的片段。

符号检索检查排名前 32 的候选，最多选出 3 个不同位置的完整函数，每段不超过 5,500 字符。找不到合适片段但有生产文件时，退回到按路径排序的首个生产文件的前 12,000 字符。v1 的片段摘要列出路径和符号名。v2 的摘要只列选中函数间的调用关系和部分方法需要的类字段名，最多 600 字符。这里的 `Parcel.gross_grams` 在完整调用图中可见，但没有进入这次的三个片段。

## 4. 生成候选，检查补丁，再跑测试

### 两种生成方式共享一次验收

**本地引擎**可以按下表追踪。定位回答的是「先看哪些函数」，补丁评分回答的是「先试哪一处改动」。001 首先检索到 `cheapest`，最后修改了排在第三位的 `Offer.accepts`。

| 源文件 | 在这里做什么 |
| --- | --- |
| [operators.py](../backend/engine/operators.py) | `expression_edits` 针对比较边界、切片端点、默认值等语法结构提出修改。 |
| [semantic.py](../backend/engine/semantic.py) | v2 结合多个 AST 节点生成候选。例如可见的函数签名唯一，调用方传入的变量与形参同名但顺序不同，就尝试按形参顺序重排。还包括区分布尔与整数、修正浅拷贝等规则。 |
| [scoring.py](../backend/engine/scoring.py) | v2 结合问题用词、片段排名和失败线索评分。候选正好落在报错行会加分。紧接着抛异常的边界判断可能只是输入校验，通常会被降权。 |
| [local.py](../backend/engine/local.py) | `synthesize` 按分数查找尚未尝试的差异。`_splice` 结合行号、缩进和 UTF-8 字节偏移拼接局部文本，避免中文前缀造成列错位。若规则无法提出新候选，任务可以提前结束。 |

**远程引擎**需要显式启用。在 [.env.example](../.env.example) 查看服务端配置项。[config.py](../backend/config.py) 校验端点，[remote.py](../backend/engine/remote.py) 把问题、选中代码与上一轮反馈（含差异，反馈字段最多 4,000 字符）发到所配端点的 `/chat/completions`，取回统一差异文本。命令行默认 `--engine local`，即使配置了密钥也要用 `--engine remote` 才会发送。Python 和 HTTP 请求还支持 `engine="auto"`，此时按密钥是否存在选择。远程请求失败会给出错误。

远程调用前先确认你有权将这些代码发给该端点。人工审批发生在补丁生成之后，只控制是否继续应用补丁。服务端配置的密钥不需要填写到浏览器里。兼容性测试使用 [MockTransport 构造响应](../tests/test_models.py)，具体厂商是否支持当前请求字段仍需按实际端点验证。

### v3 怎样从行覆盖走到多处修改

跟着 [034 的第二轮](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3)读。管理员刚换了上传限额，旧请求这时才结束。如果它照常写入，新的限额会变旧。如果它清理的是后继任务，另一个请求还可能重复拉取。

1. [基线工作进程](../backend/sandbox/_worker.py)在完整策略中记录每条生产代码行被哪些测试执行过。相同用例里即使循环多次，也只计一次。传回求解器的是失败与通过用例各自的命中数。
2. [evidence.py](../backend/engine/v3/evidence.py) 的 `prioritize` 结合词项排名、栈帧、意图和函数内最可疑行。若 F 项失败，某行被 f 项失败、p 项通过覆盖，`ochiai` 给它的分数为 `f / sqrt(F * (f + p))`，无有效命中时给零。覆盖带来关联证据，无法判断限额比较符应不应该包含等号。
3. [model.py](../backend/engine/v3/model.py) 中，一个 `Unit` 包装检索到的源码和语法树。一份 `Plan` 可包含多个位置的编辑。[lifetime.py](../backend/engine/v3/lifetime.py) 等模块利用方法之间的关系摘要，寻找先登记任务、后写入结果、最后清理的结构。关联依据来自当前项目，参考函数只在跑完后计算命中率。
4. [search.py](../backend/engine/v3/search.py) 的 `candidates` 对每个片段最多取 256 个计划。生成提案时最多检查前 64 个，跳过重复、冲突和编译不过的差异。界面显示最多三个可选计划，只有获选计划进入实际审批和验证。分数用于排序，并非成功概率。
5. 在[原始事件](../frontend/public/data/v3/runs-v3/034.json)中查找 `PLAN_PATCH`。首轮 28 分的候选把大小判断从 `<=` 改为 `<`，破坏一项测试并回滚。第二轮的 `task-ownership` 得 48 分，包含三处修改。它局部导入异步库，并在回填与清理前分别确认登记的是当前任务。两轮的选中行都是 3 个失败和 3 个通过用例覆盖，关系证据使它们可以区分。

**还有一种组合发生在两个轮次之间。** 查看 [054](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=054&version=v3)。一次深拷贝让失败数从 4 变成 1 且未新增回归。代码仍回滚，只在历史里记住有进展的差异。下一轮可以在原始片段上重新合成这个差异，再尝试与另一处不重叠的编辑一起提交。组合提案仍计一轮。该例后两轮都破坏了已有测试，因此最终没有成功补丁。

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

[workspace.py](../backend/sandbox/workspace.py) 管理副本，默认限制 5,000 个条目和 64 MiB，排除 `.git`、`.env`、虚拟环境等内容。复制时用 `lstat()` 检查条目，拒绝符号链接、硬链接、Windows 重解析点和特殊文件。每次验证使用独立的临时目录，图中表示复制关系。测试写出的缓存随当次副本一并清理。

[runner.py](../backend/sandbox/runner.py) 启动固定的 Python 子进程，剥离常规宿主环境变量，禁用 pytest 插件自动发现，使用独立的 pytest 配置。普通修复请求每次测试默认限时 15 秒，超时会尝试终止进程树。返回日志保留最多 64 KiB 的尾部内容，发生截断会加提示。[_worker.py](../backend/sandbox/_worker.py) 调用 pytest，用钩子记录每个测试的 `nodeid` 和结果。`nodeid` 是测试的完整标识，例如 `test_freight.py::test_largest_supported_load`。控制台文本用于阅读和反思，通过与否以结构化记录和退出码共同判断。

> **使用范围**。只在本机运行你信任的项目和补丁。Python 审计钩子能拦截常见的目录外写入、子进程与网络操作，不能提供操作系统级隔离，也不能防止所有越界读取、原生扩展操作或资源耗尽。仓库自带的测试和 `conftest.py` 都可能执行代码。处理陌生代码需要另行隔离主机文件、网络和资源。

### 021 怎样发现回归并回滚

打开 [021 的 v2 回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=021&version=v2)，或将第 1 节 Python 示例的题号换成 `"021"`，保留 `version="v2"`。站台的 [Slot.visible](../backend/benchmark/repos/021_platform_board/platform_slots.py) 应当在开始时刻显示列车，到达结束时刻立即隐藏，即左闭右开。

| v2 的阶段 | 检查条件 | [test_board.py](../backend/benchmark/repos/021_platform_board/test_board.py) 结果 |
| --- | --- | --- |
| 基线 | 结束时刻仍可见 | 5 项通过、2 项失败，交接时同时显示两班车 |
| 第 1 轮 | 尝试把 `instant < self.start` 变成 `instant <= self.start` | 4 项通过、3 项失败。`test_visible_from_first_minute` 从通过变成失败，撤销改动 |
| 第 2 轮 | 起点判断已恢复，只把 `instant > self.end` 改为 `instant >= self.end` | 7 项通过，交接时仅显示下一班车 |

检验回归时，计算 `set(base.passed) - set(result.passed)`。一个原本通过的测试即使变成跳过或消失，也会留在这个差集中。还要检查进程正常退出、确有通过项、无超时、无失败，并确认原先失败的具体测试已转为通过。

假设导入 `test_mode.py` 时就抛出异常，pytest 只能记录文件名。若候选修改触发了整个文件跳过，别的模块仍可能让 pytest 以 0 退出。验证节点会检查原来收集出错的每个文件是否至少有一项测试真正通过。没有足够证据时，撤回补丁。[收集阶段测试](../tests/test_collection_guard.py)覆盖了这个情形。

审查时看到的提案保存在 `attempt.diff`。成功报告的 `diff` 保留获批原文。自定义仓库如果使用 Windows 换行、带 UTF-8 BOM 或应用时发生了行号偏移，Git 可能要求不同的上下文字节。此时 [Receipt.git_diff](../backend/sandbox/patch.py) 只从已经核实的改动区域生成 `export_diff`，供命令行和下载按钮使用。可以对照[真实 Git 验证](../tests/test_git_export.py)学习如何检查应用前后的文件字节。

**复现初版 021** 时，打开 [021 的 v1 回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=021&version=v1)，启用「人工审批」后点「回放修复」，或执行第 1 节带 `--version v1` 的命令。逐轮审查并批准后，可以看到初版先误改了创建时段时的合法性检查。

| 轮次 | 候选改到了哪里 | [test_board.py](../backend/benchmark/repos/021_platform_board/test_board.py) 给出的证据 |
| --- | --- | --- |
| 1 | `Slot.__post_init__` 把 `self.start >= self.end` 放宽到 `self.start > self.end` | 零时长时段不再抛错，原先通过的 `test_invalid_slot` 失败。撤销。 |
| 2 | `Slot.visible` 误把开始时刻也排除 | `test_visible_from_first_minute` 失败。撤销。 |
| 3 | 可见性判断的终点 | 把 `instant > self.end` 改为 `instant >= self.end`，保留原有通过项，交接时不再同时显示两班车。 |

### 回滚后怎样选下一批函数

在验证终端点「反思」，或在 `SELF_HEAL_REFLECT` 查看 `ev.summary` 和 `ev.query`。021 的 v2 首轮摘要会说明新增的 `test_visible_from_first_minute` 回归。查询只保留仍失败的原始测试线索 `handover_to_next_service empty_after_last_train`。发生回归时，v2 从新查询里去掉这轮新增的回归名称，并舍弃这轮的栈帧和异常类型。回滚后代码已恢复，临时错误带来的线索可能指错方向。v1 的查询会取前 3 个失败名，可能把新增的回归也带回检索。

下一轮回到 `LOCALIZE`，复用基线和原始索引。本地引擎跳过已尝试的差异。v2 在排名前 32 的备选中优先保留上轮的目标函数，再看已访问函数调用过但尚未入选的函数，然后是其他新命中，最后才是其余看过的函数。每次仍最多选 3 段。

用 [005 的 v2 回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=005&version=v2) 检验这个顺序。第 1 轮检索 `minimum_rooms`、`Meeting.window` 和 `peak_occupancy`，误把会议结束时间的加法改成减法，引起两项回归。第 2 轮保留 `Meeting.window`，沿 `peak_occupancy` 的调用边找到先前未选中的 [occupancy_events](../backend/benchmark/repos/005_room_overlap/occupancy.py)。在同一分钟，离场事件的变化量是 −1，入场是 +1。去掉排序键中的负号后，离场排在入场之前，会议室可以立即复用。该轮 7 项测试全部通过。

## 5. 从点击「运行修复」追到历史记录

前面的 Python 示例把事件放进内存列表。走 HTTP 时，[main.py](../backend/main.py) 创建默认应用，[api.py](../backend/api.py) 提供接口，[service.py](../backend/service.py) 管理任务与人工决策，[history.py](../backend/history.py) 写 SQLite。图节点依旧使用同一个 `run_repair`。独立测试服务直接导入应用工厂并传入临时配置，不读取个人的环境文件或审计库。

**为什么进程退出后还要等日志？** pytest 退出时，输出管道里可能还有数据，最后一次写数据库也可能尚未返回。[读取线程](../backend/sandbox/runner.py)在进程结束后读到文件尾，随后才关闭管道。服务立即保存首行，对后续连续日志分批写入 SQLite，遇到状态变化会先写完暂存行。每行仍有自己的序号，重连时可从批次中间继续读。一个批次里若长时间没有新行，剩余内容会等下一条事件到达再刷新。

可以运行[真实浏览器矩阵](../frontend/e2e/matrix.spec.ts)验证整个过程。在 `frontend` 目录构建后执行 `npm run test:matrix`，浏览器会逐题下载候选并审批。检查项包括每次 pytest 的总结行、连续的事件序号和 SQLite 最终报告。仅检查序号不足以发现管道在读取结束前被关闭，因为还没读到的日志不会分配序号。

在本机服务启动后，用另一个 PowerShell 窗口跑一次不需人工审批的 001。`curl.exe -N` 会边收到数据边显示。最后一行命令只取任务状态。

```powershell
$base = 'http://127.0.0.1:8765/api/runs'
$body = '{"case_id":"001","version":"v2","engine":"local","hitl":false}'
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

**验证时点停止会怎样？** 取消在节点边界生效，当前 pytest 可以先结束。通过的补丁在进入最终报告前仍持有回滚凭据。服务端在同一把锁下处理取消和进入最终报告两件事。若先接受取消，运行器会撤回补丁并清空最终导出。若先进入最终报告，再来取消就会收到 HTTP 409。[取消测试](../tests/test_cancel.py)用同步事件固定这两个时序，避免靠睡眠猜测线程进度。

想观察完整审批期限，可以单独执行 `python -m scripts.approval_soak`。它会启动使用临时数据库和随机端口的本机服务，断线重连两次，等十分钟再尝试批准。正常结果应是等待超时、未应用补丁、过期审批被拒绝。

**为什么能断线重连？** 默认数据库 `.local/audit.sqlite3` 里，`runs` 保存任务，`events` 用 `(run_id, seq)` 标识事件，`patches` 用 `(run_id, attempt)` 标识候选。客户端传入 `Last-Event-ID` 请求头或 `?after=40`，服务端只返回大于两者较大值的序号。前端也会丢弃已处理的旧事件。

如果在等待审批时关闭了网页，可以重新连接本机服务，打开「任务历史」，选中仍在等待的任务。第一条索引事件记录了实际执行器、推理引擎、版本、策略和审批开关。即使还没有终态报告，重新连接的页面也能还原这次运行的配置。审批只对当前轮次有效，不会在重连后自动批准。

这里持久化的是历史记录，活动工作区和审批条件驻留在单个服务进程。服务重启时 `History.recover` 把遗留的运行中和等待中任务标为错误。请以单进程方式运行本地服务。数据库可能保留源码片段和日志，按项目源代码的敏感级别保管。

**进程突然退出，怎样区分已经回滚和来不及验证？** 记录回滚事件时，SQLite 在同一笔事务里将对应补丁标为 `rolled_back`。第二轮审批时进程中断，重启后第一轮仍保留原来的批准与回滚结果。第二轮尚未批准，记为 `interrupted` 和 `not_applied`。如果已经批准却没有写入最终结论，就保留批准记录，把结果标为 `interrupted`，避免误报成功或回滚。服务不会补造测试报告，也不允许对旧任务继续审批。

[进程中断测试](../tests/test_recovery_process.py)在独立子进程中执行 021 的 v1，在第二轮等待时退出。父进程打开同一个临时数据库，核对补丁、事件顺序和过期审批，最后运行一道新题。[服务测试](../tests/test_service.py)还检查了多次恢复与异常报告的情况。

<a id="project-tests"></a>
### 换成自己的可信 Python 项目

先确认这个项目怎样发现测试。假设一个项目有 6 条普通测试，另有一条放在 `legacy_spec.py` 的规则。只跑默认文件名就会漏掉最后一条，修复器可能据此误判成功。在项目的 `pyproject.toml` 中，下面的配置可以让 pytest 收集两种文件名。

```toml
[tool.pytest.ini_options]
python_files = ["test_*.py", "*_spec.py"]
```

[collection.py](../backend/sandbox/collection.py) 从根目录的 pytest 配置中仅读取 `python_files`、`python_classes` 和 `python_functions`。[runner.py](../backend/sandbox/runner.py) 校验后在副本外重新生成配置。只接受简单名称和通配符，拒绝路径或命令行参数。沙箱扫描整个副本，自动把根目录和现有的 `src/` 加入导入路径，忽略项目的 `testpaths`、`pythonpath` 与 `addopts`。项目依赖特殊插件或目录布局时，实际收集集合可能不同，需要在原有 CI 中复验。

自定义测试文件仍会出现在调用图中，检索器会将它们排除在候选代码片段之外。补丁引擎还会独立核对文件名，防止通过修改测试取得成功。运行 `python -m pytest -q tests/test_collection_patterns.py tests/test_graph.py::test_custom_suite_prevents_false_success_and_is_read_only`，可以看到额外失败会阻止导出，连带改动源码和测试的补丁也会整体被拒绝。

1. 先审查项目、测试和 `conftest.py`。在后端 Python 环境中安装项目需要的依赖。请留意插件自动加载和项目的 pytest 配置受到限制，依赖这些设置才能运行的测试可能无法复现。
2. 在 RepoPilot 根目录的 `.env` 中填写 `REPOPILOT_TRUSTED_REPOS`，多项用分号分隔。例如 `REPOPILOT_TRUSTED_REPOS=D:\code\freight`。换成自己确认可信的本地项目绝对路径。路径按目录精确匹配，登记父目录不会自动允许子项目。
3. 重启服务，在本机模式的项目选择框切到「本地路径」，填写同一路径及问题描述。也可直接运行下列命令，替换路径和预期行为。程序先跑基线，审批只控制后续候选补丁的应用。命令行的 `--path` 和 `--case` 二选一。

```powershell
.\.venv\Scripts\python.exe -m backend --path 'D:\code\freight' --issue '满载时应允许选择铁路报价' --review
```

## 6. 用 MCP 单独操作代码工具

MCP 即模型上下文协议，客户端可以发现工具和参数，再用 JSON-RPC 调用。修复图直接复用索引、补丁和测试模块。MCP 服务把这些能力开放给外部客户端，拥有自己的一份临时工作区。工作台上刚修好的任务不会自动改变 MCP 服务里的文件。

- [registry.py](../backend/mcp_server/registry.py) 用 FastMCP 注册工具，`list_tools` 和 `call_tool` 负责发现与调用。它还校验多余参数，在内存中保留近期调用的状态和耗时。
- [schema.py](../backend/mcp_server/schema.py) 定义结构化返回值，包括题号 `case_id` 和修订号 `revision`。
- [session.py](../backend/mcp_server/session.py) 用 `Scratch` 持有副本、原始快照和互斥锁。每次成功应用补丁都会更新索引并增加修订号。工具调用相互独立，但同一服务实例共享这份副本，直到实例关闭。适合单个可信客户端。
- [__main__.py](../backend/mcp_server/__main__.py) 提供标准输入输出传输。让 MCP 客户端在仓库根目录启动 `.\.venv\Scripts\python.exe -m backend.mcp_server --case 001`。本机 FastAPI 也提供 Streamable HTTP 地址 `http://127.0.0.1:8765/mcp/`。可用 `REPOPILOT_MCP_CASE` 指定题号，默认 001。

| 按照这个顺序试用 | 参数与返回 |
| --- | --- |
| `get_repo_map` | 传入 `max_chars`，查看符号摘要、文件列表和当前修订号。 |
| `read_code_slice` | 传入 `tariffs.py` 和起止行 11、14，确认目标条件。 |
| `search_symbol_refs` | 用 `book_freight` 查看定义、导入和调用位置。 |
| `run_pytest_sandbox` | 把上次回复的 `revision` 作为 `expected_revision` 传入，运行基线，检查通过与失败的测试标识。 |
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

要看 Python SDK 如何连上 HTTP 服务，运行 `python -m pytest -q tests/test_mcp_http_client.py`。[这个例子](../tests/test_mcp_http_client.py)在随机本机端口启动 Uvicorn，使用 SDK 的 `ClientSession` 完成初始化、列出六种工具，读取 021 题后应用一份经过审查的补丁。旧修订号被拒绝，新修订号运行真实 pytest，最后逐项核对工具审计。该测试的补丁由客户端提供，不计入修复器的成功率。

## 7. 浏览器里的四个视图

先打开 [frontend/src/main.tsx](../frontend/src/main.tsx)，它把 React 应用挂载到 [index.html](../frontend/index.html)。[App.tsx](../frontend/src/App.tsx) 根据地址的 `#/repair`、`#/graph`、`#/eval` 或 `#/tools` 切换页面。[vite.config.ts](../frontend/vite.config.ts) 使用相对资源路径，支持部署在 GitHub Pages 的仓库子目录。

**为什么面试现场双击一个 HTML 就能回放？** 在 `frontend` 执行 `npm run build:offline` 时，[build_offline.mjs](../frontend/scripts/build_offline.mjs) 让 Vite 将界面代码合并成一个模块，把样式、图标、字体和第三方许可一起保存。它只读取已公开的题目、实测轨迹、工具清单和评测文件，写入不可执行的 JSON 标签。写入前先转义小于号，日志中的源代码不能提前关闭标签。

单文件里的 [api.ts](../frontend/src/api.ts) 从页面读取这些标签，阻止连接本机服务。线上页面和单文件共用同一个回放状态机。切换题目时不需要网络，点击批准仅推进已保存的事件。运行 `npm run test:offline`，[检查脚本](../frontend/scripts/check_offline.mjs) 会将浏览器设为离线，从磁盘打开页面，逐份比对全部内嵌数据文件，走完 021 的两轮审批，再检查下载的补丁与原始评测结果。

### 对照 021 的两个版本

1. 直接进入工作台时，默认题号为 034，算法版本为 v3。打开项目选择器，输入 021。在流程栏「LangGraph」旁边找到版本下拉框，切换到 v1。任务运行、暂停或等待审批时要先结束当前任务。打开历史记录时，版本随记录固定。
2. 离线模式读取 [v2 的记录](../frontend/public/data/v3/runs-v2/021.json) 或 [v1 的记录](../frontend/public/data/v3/runs-v1/021.json)。地址中的 `#/repair?case=021&version=v1` 可以直接定位初版。实时模式把版本写入下一次 `POST /api/runs` 的请求体。
3. 打开[评测看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval)，默认先看冻结后的 30 题。切换到「首批题」并选 021，点「回放 v1 完整流程」或「回放 v2 完整流程」，会切回对应版本的离线工作台。三种策略的逐轮数据都可查，工作台录制的是完整策略。

| 想追踪的交互 | 建议阅读的源码 |
| --- | --- |
| 选题、连接本机、查看历史 | [Dialogs.tsx](../frontend/src/Dialogs.tsx) 管理弹窗，[api.ts](../frontend/src/api.ts) 封装请求与补丁下载。 |
| 回放与实时数据怎样互换 | [types.ts](../frontend/src/types.ts) 声明事件类型，[useRun.ts](../frontend/src/useRun.ts) 用定时器重放 [001.json](../frontend/public/data/v3/runs-v3/001.json)，或通过 `EventSource` 追加本机事件。倍速只改变展示节奏。 |
| 同时切换节点、代码树、补丁和终端 | [Repair.tsx](../frontend/src/Repair.tsx) 选择轮次，[Explorer.tsx](../frontend/src/Explorer.tsx) 展示文件与符号，[Terminal.tsx](../frontend/src/Terminal.tsx) 显示基线与所选轮次的 pytest 输出，「反思」汇总各轮反馈。 |
| 红绿两列怎样逐行对齐 | [diff.ts](../frontend/src/diff.ts) 解析文件头、差异块和行号，[DiffView.tsx](../frontend/src/DiffView.tsx) 呈现并排或统一视图。真正的补丁校验在 Python 端。 |
| 从函数跳到调用方 | [GraphView.tsx](../frontend/src/GraphView.tsx) 读取 `files`、`symbols`、`calls` 和 `imports`，可查找符号、切换节点、查看签名及所属文件。 |
| 比较策略及失败轮次 | [evaluation.ts](../frontend/src/evaluation.ts) 定义指标类型，[EvalView.tsx](../frontend/src/EvalView.tsx) 用 Recharts 展示结果。[Study.tsx](../frontend/src/Study.tsx) 按题组展示配对结果、消融、逐题诊断与补充验收。 |
| 检查工具协议与拒绝记录 | [ToolsView.tsx](../frontend/src/ToolsView.tsx) 展示 [实测调用样例](../frontend/public/data/tools.json)。本机模式可以调用只读工具，读取 `/api/tools` 的工具清单和审计记录。 |

调整配色和通用样式先看 [global.css](../frontend/src/global.css)，调整工作台分栏和手机布局看 [repair.css](../frontend/src/repair.css)。

## 8. 读懂项目测试和修复评测

项目功能测试放在 [tests](../tests)。[开发题库](../backend/benchmark/repos) 包含 40 个刻意保留缺陷的 Python 微型工程，[冻结后题库](../backend/benchmark/blind_repos) 包含 30 个。合计边界、状态、异步、解析、回归各 14 个。题库基线本来就应有失败。下面的第一条命令检查项目功能，其余命令分别核对主实验、组件消融、补充验收、输入变体和公开报告。它们保留已提交的报告和回放文件。

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m backend.benchmark.run_swe_eval --check
.\.venv\Scripts\python.exe -m backend.benchmark.v3_controls --check
.\.venv\Scripts\python.exe -m backend.benchmark.v3_acceptance --check
.\.venv\Scripts\python.exe -m backend.benchmark.robustness --check
.\.venv\Scripts\python.exe -m backend.benchmark.v3_report --check
```

### 主实验核对什么

[catalog.py](../backend/benchmark/catalog.py) 按题号加载 `case.json`，清单只含题号、类别、标题和问题描述。具体行为由各题的 pytest 测试约束。[run_swe_eval.py](../backend/benchmark/run_swe_eval.py) 默认通过 [generalization.py](../backend/benchmark/generalization.py) 跑三个版本，每版 70 题、3 种策略，共 630 次独立修复任务。一次任务包含基线和零次或多次补丁验证。各组固定本地引擎与 LangGraph，每次测试限时 30 秒，检查题库指纹和各组基线是否一致。基线异常将中止评测。错误候选导致的超时计入失败与回滚，[记录器](../backend/benchmark/recording.py) 会核对退出码、耗时和回滚状态。

每一次 `LOCALIZE` 事件中的 `targets` 按检索顺序保存片段标识。待求解结束，[localization.py](../backend/benchmark/localization.py) 才读取[开发题位置标注](../backend/benchmark/locations/)及[新题位置标注](../backend/benchmark/blind_locations/)并比较排名。每题指定一个参考函数，标注不进入模型、索引或测试副本。打开 [005](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=005&version=v2)，注意首轮没有召回 `occupancy_events`，第二轮才选中。对照 [026](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=026&version=v2)，那里三次检索都包含参考函数，但候选没有表达需要的排序规则。

| 策略 | 如何选代码 | 预算 |
| --- | --- | --- |
| `Baseline-SingleFile` | 用问题中的词与文件名、源码匹配，选一个生产文件的前 12,000 字符 | 最多一次 |
| `SingleShot-AST` | 以问题描述检索函数，不引入基线失败线索 | 最多一次 |
| `RepoPilot-Full` | 检索函数，使用验证反馈重试。v2 从基线开始引入失败线索，v3 还使用生产行覆盖 | 最多三次 |

核对命令比较关键修复决策和指标，忽略时钟和平台相关的报错格式。要另存 v3 实验，运行 `python -m backend.benchmark.run_swe_eval --version v3 --output .local/walkthrough`。不加参数会更新三版主实验结果及 210 份回放。单独运行 v3 时默认输出到 `.local/latest`。历史的 40 题用 `--version both --check` 重跑 v1 与 v2。

### v3 在冻结后怎样验证

[freeze.py](../backend/benchmark/freeze.py) 按文件内容校验求解器与题库。[register_blind.py](../backend/benchmark/register_blind.py) 在推理前逐题复现故障和验收前置条件。新增项目不进入开发目录，额外测试与参考位置也放在项目外。[v3_controls.py](../backend/benchmark/v3_controls.py) 保留预算、基线和验证路径，执行 5 组共 350 次组件实验。切断调用图边只影响开发题 031。去掉静态关系摘要会失去 9 题，包含新盲测的 043 和 056。移除行覆盖保住了通过项，降低了曾回归的题数。

[robustness.py](../backend/benchmark/robustness.py) 在开发集运行 240 次输入变体，用于检查对命名与题面线索的依赖。[v3_acceptance.py](../backend/benchmark/v3_acceptance.py) 对成功补丁去重，检查原测试及补充验收。[v3_report.py](../backend/benchmark/v3_report.py) 汇总[主实验记录](../backend/benchmark/experiments/v3.json)和独立实验，生成[评测报告](V3_REPORT.md)、[45 题逐题复盘](V3_CASEBOOK.md)与[看板诊断数据](../frontend/public/data/v3/diagnostics.json)。

### 如何追查候选缺失与排序损失

[candidate_audit.py](../backend/benchmark/candidate_audit.py) 在运行中只记录传给 v2 合成器的上下文或 v3 生成的候选，图结束后再做补丁去重。先验证提案顺序和基线与归档一致，再将每份补丁单独放入一个全新副本。v3 复核每轮前 64 个基础计划中可渲染的修改，还包括实际尝试的跨轮组合。补充验收只在原测试通过后运行。用 Python 3.11 执行 `python -m backend.benchmark.candidate_audit --check` 检查 v2 的旧 15 题，另加 `--blind` 检查 v3 的新 30 题。[前端复核面板](../frontend/src/ExtraStudy.tsx)可展开每份补丁与原始排名。

### 模型输出怎样进入同一套验证

远程路径仍接收 Unified Diff。[完整函数适配器](../scripts/function_adapter.py)要求恰好一个同签名的检索函数。[结构化适配器](../scripts/structured_bridge.py)只接收片段编号和多行函数体，恢复原来的签名、装饰器与缩进，按原行号生成补丁。两者都不会读取题库或执行回答。改变格式不构成安全隔离，运行前仍需审阅补丁和确认项目可信。

[model_report.py](../backend/benchmark/model_report.py) 从归档还原检索输入、转换输出、审批摘要和验证账目。`python -m backend.benchmark.model_report --check` 不需要权重，也不会发起推理。[本机实验记录](LOCAL_MODEL_RESULTS.md)区分未应用、运行后回滚和通过三种状态。[跨来源复核](TRANSFER_RESULTS.md)另用 CPython 3.12 与固定上游项目，不并入自建题。[extra_report.py](../backend/benchmark/extra_report.py)只读取记录并检查一致性。

### 追踪一条 v4 提案

Protocol v4 是单独冻结的本机实验。线上 Pages 展示归档，不启动本机推理。原来的 LangGraph 运行路径和 MCP 工具保持原样。建议从[四协议漏斗](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4)点进单题，沿着以下顺序读一份回答。

| 阶段 | 从哪读起 | 核对项 |
| --- | --- | --- |
| 提出修改 | [`compose`](../backend/engine/v4/protocol.mjs) 和 [`evidence`](../backend/harness_v4/protocol.py) | Node.js 生成行号与 JSON Schema，Python 传入当次需求、生产文件、基线失败和此前反馈。题号只用于编排名单。 |
| 验证范围 | [`translate` 与 `render`](../backend/harness_v4/edits.py) | 原文决定 `old_lines`。两段都针对原始版本，自后往前替换。单段预检失败即拦截整份回答。 |
| 查看回滚 | [`run_proposal`](../backend/harness_v4/execution.py) 和 [`retry`](../backend/harness_v4/feedback.py) | 只应用已审阅的补丁。旧通过项丢失时，算出缺失用例并把对应断言与值放在下轮反馈前面。 |
| 验证得分 | [`audit`](../backend/benchmark/v4_verify.py) 和 [`replay`](../scripts/replay_v4.py) | 前者重建消息与计分，不执行候选。后者在受信环境中按归档摘要复跑原测试与追加验收。 |

阅读单题时先展开 `turns[n].response.choices[0].message.content`，再对照 `proposal.cleaning`、`edits`、`diff` 与 `sha256`。出现 `test: null` 表示这一轮没有进入 pytest。最后看 `extra`，只有原测试全过才有补验结果。[预注册协议](V4_HARNESS_PROTOCOL.md)和[本机实验报告](LOCAL_MODEL_RESULTS.md)给出了完整流程与复验命令。

### 回看旧版 v2 的五个对照条件

[controls.py](../backend/benchmark/controls.py) 通过 Python 驱动在节点边界更改一个条件，保留三次尝试预算、基线、补丁检查和回滚流程。`reference` 重跑完整 v2，逐题核对其候选、测试标识与回滚结果是否匹配 LangGraph 的记录。每个条件都运行 40 题，下面的数据来自 [controls.json](../backend/benchmark/controls.json)。

| 条件 | 改动 | 首轮通过题数 | 三轮内通过题数 |
| --- | --- | ---: | ---: |
| `reference` | 完整 v2 | 18 | 26 |
| `v1-edits` | 仅在生成候选和评分时使用 v1 | 4 | 11 |
| `v1-retrieval` | 构建索引和定位时使用 v1 | 18 | 24 |
| `no-calls` | 清空调用边，保留 BM25 | 18 | 25 |
| `no-trace` | 清空失败线索，仍排除试过的补丁 | 17 | 26 |
| `no-exploration` | 清空已访问函数记录，重试时取消对新函数的优先排序 | 18 | 24 |

回到 001，完整 v2 首轮就修复了 `Offer.accepts`。`no-trace` 首轮误改 `Parcel.gross_grams`，第 2 轮才修复 `Offer.accepts`。这解释了为什么只看三轮内的总数会漏掉首次定位的差别。再看 005，完整 v2 在第 2 轮通过，`no-exploration` 三轮内未通过。组件之间会互相影响，各行的差值不能相加。

### 读分数时先看分母

**这组实验只覆盖自建工程。** [当前报告](V3_REPORT.md)把 001–040 归入开发集，完整 v3 在这部分通过 40/40。冻结后另写的 041–070，v3 通过 3/30，v2 通过 1/30。v3 曾在 25 题改到参考函数，22 题仍未通过。不能只展示混合汇总。

[历史报告](SWE_BENCH_REPORT.md) 中，完整组的三轮内通过数从 v1 的 11/40 变成 v2 的 26/40。001–025 参与过规则调优，v2 在这些开发题上通过 25/25。固定算法后独立编写的 026–040 中，只通过了 033，即 1/15。两组差距很大。这里未使用官方 SWE-bench 数据，不能用这些数字估计真实开源项目或远程模型的修复率。

- [metrics.py](../backend/benchmark/metrics.py) 按题统计 Pass@1 和 Pass@3，即首轮和最多三轮内通过整套测试的比例。回归率也按题统计，任何一轮破坏了基线通过项都算，即使后来成功回滚。语法合法率的分母则为生成的补丁数。
- 上下文节省先逐题算 `1 - context_tokens / full_tokens`，再求平均。001 的 v2 是 `1 - 211 / 302 ≈ 30.13%`。分子只取最后一次定位选中的片段与紧凑摘要，分母用全部已索引生产代码。两者都按最长 8 个字符的英文字母、数字、下划线组合及单个中文字符、标点来估算。测试、问题描述、失败反馈和前几轮开销不计入，无法换算为模型账单。小项目的摘要可能使节省率为负。
- [results.json](../backend/benchmark/results.json) 保留旧版逐题证据，[report.py](../backend/benchmark/report.py) 生成表格，[case_notes.md](../backend/benchmark/case_notes.md) 记录案例分析。[test_evidence.py](../tests/test_evidence.py) 可交叉核对报告与两版回放。[export_tools.py](../backend/benchmark/export_tools.py) 单独录制 MCP 调用示例。

### 最后动手查三个问题

1. **界面显示成功，为什么源文件还在报错？** 任务结束后临时副本被清理，实际交付物是补丁。工作台的「下载此轮补丁」会保存当前选中的轮次，包括已回滚的候选。请先切到通过验证的那一轮，核对 `Report.diff`，再在版本控制中审查差异并另行验证。
2. **如何确认失败不会污染下一轮？** 读 [test_graph.py](../tests/test_graph.py) 的 `test_real_drivers_agree_after_regressions_and_repeated_review`。它使用 v1 的 021，核对两种运行器的三次审批、前两轮回滚以及原始源码字节是否保持一致。
3. **如何查明重连时从哪里继续？** 对照 [test_api.py](../tests/test_api.py) 的事件流测试、[test_service.py](../tests/test_service.py) 的审批竞争测试和 [history.py](../backend/history.py) 的 `read`。给同一任务记录最后处理的 `seq`，再以它作为 `after` 参数，确认首条新事件序号更大。
