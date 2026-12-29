# 寒假三天吃透 RepoPilot-Agent

[返回文档导航](README.md) · [架构图](ARCHITECTURE_AND_WALKTHROUGH.md#状态图的分支) · [面试演示](INTERVIEW_PLAYBOOK.md#三分钟现场演示)

三天只追一件事。旧的上传限额查询回来晚了，为什么能把新策略弄乱？看完之后，你应该能在白纸上画出修复流程，给出一个必须回滚的例子，再解释为什么编译成功离修好项目还有距离。

## 开始前的 10 分钟

先打开 [034 的回放](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3)，记下两轮的结果。第一次看到这些词时，可以这样理解。

- **基线**是改代码前跑一次测试，记下哪些已经通过，哪些原本失败。改完后，原先通过的用例丢了，就要查**回归**。
- **AST** 是 Python 读懂源码后得到的树。沿树可以区分“这里只读取了名字”和“这里调用了函数”。
- **Unified Diff** 是一张带上下文的改动清单。`-` 表示原来的行，`+` 表示替换后的行。能编译只说明代码在语法上成立。
- **MCP** 让客户端先询问有哪些工具，再按公布的名字和参数调用。这里用 FastMCP 注册工具。

本手册按 Windows PowerShell、Git 和 Python 3.11 编写。只读源码和做四个练习无需 Node、GPU、模型密钥或运行中的服务。已有项目就从仓库根目录开始。新电脑先执行 `git clone https://github.com/eason20050822/repopilot-coding-agent.git`，再执行 `cd repopilot-coding-agent`。

```powershell
if (!(Test-Path .\.venv\Scripts\python.exe)) { py -3.11 -m venv .venv }
$py = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $py -m pip install -r requirements-dev.txt
& $py -m pytest --version
```

## 核心必读的 6 个源码文件

按表中顺序阅读。先在编辑器里搜索函数名，找到输入和返回值，再读函数内部。

| 天数 | 文件 | 只跟这几处 | 在纸上记下 |
| --- | --- | --- | --- |
| 1 | ① [graph/runner.py](../backend/graph/runner.py) | `run_repair`、`STEPS`、`_langgraph`、`_route` | 谁创建工作副本，哪个条件会提前结束 |
| 1 | ② [graph/nodes.py](../backend/graph/nodes.py) | `reproduce_bug`、`localize`、`hitl_approval`、`apply_and_verify`、`self_heal_reflect` | 失败证据、审批结果、回滚记录分别在哪一步产生 |
| 2 | ③ [indexer/analysis.py](../backend/indexer/analysis.py) | `Module.visit_Call`、`link` | 怎样从一个函数调用得到一条有方向的边 |
| 2 | ④ [indexer/index.py](../backend/indexer/index.py) | `RepoIndex.build`、`refs`、`search` | 名字、符号位置和调用者如何查到，为什么 v3 单独处理测试文件 |
| 2 | ⑤ [sandbox/patch.py](../backend/sandbox/patch.py) | `apply_diff`、`_check_snapshot`、`_commit`、`Receipt.rollback` | 写入前检查什么，写入后靠什么撤销 |
| 3 | ⑥ [mcp_server/registry.py](../backend/mcp_server/registry.py) | `RepoServer.list_tools`、`RepoServer.call_tool`、`build_mcp` | 工具名、输入约束和执行函数如何对应 |

## 第 1 天 · 沿状态图跟完一次修复

**约 60 分钟。** 在仓库根目录运行一次本地确定性引擎。看清每轮 Diff 后，分别输入 `y` 批准验证。

```powershell
& $py -m backend --case 034 --version v3 --runner langgraph --engine local --review --verbose
```

对照[状态图](ARCHITECTURE_AND_WALKTHROUGH.md#状态图的分支)找出 `GENERATE_DIFF → HITL_APPROVAL → APPLY_AND_VERIFY`。开启人工审批后，拒绝会产生 `rejected` 状态，`_route` 把它送到 `FINAL_REPORT`，这一轮没有应用补丁。

两轮都批准时，第一轮引入 1 项回归，验证器在 `finally` 中回滚。第二轮保护了**写缓存和清除任务**两处操作，6 项测试全部通过。可以在[原始项目](../backend/benchmark/repos/034_policy_cache/)里找 `PolicyCache._refresh`。旧请求有权结束，却无权替代已经换新的任务。试着把这条规则讲给没读过代码的人。

### 先做一份练习副本

以下命令从 Git 当前提交导出练习所需文件。副本放在系统临时目录，复用原来的 Python 环境。它不包含原仓的 `.git`、`.env` 或实验结果。后面只编辑 `$lab` 下的文件。

```powershell
$repo = (Get-Location).Path
$lab = Join-Path ([IO.Path]::GetTempPath()) ("RepoPilot-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $lab | Out-Null
git archive --format=zip --output="$lab\src.zip" HEAD -- pyproject.toml 'backend/*.py' 'backend/benchmark/repos/*/case.json' 'tests/*.py'
if ($LASTEXITCODE) { throw 'git archive failed' }
& $py -m zipfile -e "$lab\src.zip" $lab
if ($LASTEXITCODE) { throw 'unzip failed' }
Set-Location -LiteralPath $lab
& $py -c 'import backend; print(backend.__file__)'
```

打印的路径应带 `RepoPilot-` 和一串随机字符。用编辑器打开这个临时目录。命令里的 `-B` 禁止写入 Python 字节码缓存，避免快速改回同长度的代码时读到旧结果。跨天重新打开终端时，回到仓库根目录，重新设置 `$py` 并新建一份练习副本。

**四次实验共用同一个方法。** 先运行每节的命令看绿色结果，改指定的一行并保存，再运行同一命令看失败。读完报错后，在临时目录执行下面两行恢复原版并复测，确认变绿再继续。这会覆盖练习副本中的所有改动，笔记请另存。

```powershell
& $py -m zipfile -e "$lab\src.zip" $lab
& $py -B -m pytest -q $test --tb=short
```

### 实验 1 · 审批消息变成普通日志

```powershell
$test = 'tests/test_graph.py::test_review_fails_closed_without_approval'
& $py -B -m pytest -q $test --tb=short
```

在 `backend/graph/nodes.py` 的 `hitl_approval` 中，把 `rt.log("等待人工批准", "approval")` 改成 `rt.log("等待人工批准", "info")`。

**实测 2 通过 → 2 失败 → 2 通过。** 两个场景分别是没有审批回调和明确拒绝。拒绝行为仍生效，但测试找不到 `e.kind == "approval"` 事件。连接本机服务时，前端靠事件类型识别这次停顿。还原后，画出拒绝和批准两条路径。

## 第 2 天 · 从一条调用边追到安全回滚

**约 75 分钟。** 先对照[调用图谱](https://eason20050822.github.io/repopilot-coding-agent/#/graph)读文件 ③、④。在 `Module.visit_Call` 里找到 `"call"`，再到 `link` 中找 `calls.add`。前者记录“这里发生调用”，后者在调用者和目标都能解析时建立有向边。动态分派不一定能静态解析。

v3 的 `RepoIndex.build` 会单独为生产代码重建调用关系，避免测试模块影响调用目标的解析。回到文件 ②，看 `reproduce_bug` 怎样收集生产行覆盖，`localize` 怎样把覆盖数据送进候选排序。**执行过一行代码只是线索**，还要用业务约束判断该怎样改。

### 实验 2 · 把调用记成读取

```powershell
$test = 'tests/test_indexer.py::test_alias_reexport_and_method_calls_are_resolved'
& $py -B -m pytest -q $test --tb=short
```

在 `backend/indexer/analysis.py` 的 `visit_Call` 中，把 `self._site(node.func, name, "call")` 改成 `self._site(node.func, name, "read")`。

**实测 1 通过 → 1 失败 → 1 通过。** 在集合差异里找 `service.py:checkout → pkg/cart.py:Cart.price`。函数定义还在，调用边却消失了。还原后试着说明查到同名函数和找到它的调用者各需要什么信息。

### 实验 3 · 让回滚忘记自己已执行

沿文件 ⑤ 的 `apply_diff` 往下读。它先解析所有改动块，校验路径、上下文和写入前快照，再尝试提交。写入中途失败时，`_commit` 会尝试逆序撤销已写入的文件。写入完成后若测试失败，则由图节点用 `Receipt.rollback` 撤销。这两个失败时点要分开讲。

```powershell
$test = 'tests/test_patch.py::test_roundtrip_bytes_and_idempotent_rollback'
& $py -B -m pytest -q $test --tb=short
```

在 `backend/sandbox/patch.py` 的 `Receipt.rollback` 中，把 `self._undone = True` 改成 `self._undone = False`。

**实测 16 通过 → 16 失败 → 16 通过。** 第一次回滚已经恢复原文件，第二次却又想撤销。`_check_snapshot` 发现当前内容和预期的补丁后快照不符，报 `File changed since review`。保留这道检查能避免覆盖后来写入的内容。16 种情况覆盖换行格式、文件头标记和修改前后是否带末尾换行。

**今日自测**　用两句话解释幂等性。一次回滚恢复原字节。对同一张回执再回滚一次，结果应保持不变。

## 第 3 天 · 让其他客户端调用工具，再讲清评测

**约 60 分钟。** 打开 [MCP 工具页](https://eason20050822.github.io/repopilot-coding-agent/#/tools)，在文件 ⑥ 的 `build_mcp` 里逐个找 `@server.tool`。客户端先用 `tools/list` 取到名字和参数结构，再用 `tools/call` 调用。stdio 通过进程的标准输入输出通信，Streamable HTTP 使用本机的 `/mcp/` 路径。工作台修复任务和 MCP 各用自己的临时副本。

| 操作 | 工具名 | 看返回结果时关注什么 |
| --- | --- | --- |
| 读结构、读片段、查引用 | `get_repo_map`、`read_code_slice`、`search_symbol_refs` | 路径、行号和当前修订号 `revision` |
| 在副本里应用补丁 | `apply_unified_diff` | 带上之前读到的 `expected_revision` 可拒绝过期修改 |
| 验证并看净变化 | `run_pytest_sandbox`、`git_diff_summary` | 测试结果和文件增删行数是两类证据 |

### 实验 4 · 只改一个工具的名字

```powershell
$test = 'tests/test_mcp.py::test_http_negotiation_catalog_and_repair'
& $py -B -m pytest -q $test --tb=short
```

在 `backend/mcp_server/registry.py` 的 `build_mcp` 中，把 `async def git_diff_summary() -> Summary:` 改成 `async def diff_summary() -> Summary:`。保留原缩进、装饰器和函数体。

**实测 1 通过 → 1 失败 → 1 通过。** 注册数量还是 6，`tools/list` 返回的集合却少了 `git_diff_summary`、多了 `diff_summary`。旧客户端按原名调用会失败。这个实验通过测试客户端访问内存中的 HTTP 应用，无需手动开端口。

恢复后回到项目根目录，执行四组原始测试，一共应有 **20 项通过**。临时副本只用于练习，关闭编辑器后可在系统临时目录中移除刚才打印的那一个随机目录。

```powershell
Set-Location -LiteralPath $repo
& $py -m pytest -q `
  tests/test_graph.py::test_review_fails_closed_without_approval `
  tests/test_indexer.py::test_alias_reexport_and_method_calls_are_resolved `
  tests/test_patch.py::test_roundtrip_bytes_and_idempotent_rollback `
  tests/test_mcp.py::test_http_negotiation_catalog_and_repair
```

### 最后 5 分钟 · 关掉屏幕试讲

1. **怎样防止误改？** 画出审批、临时副本、编译、pytest、回滚五步。补充说明测试会执行代码，只使用可信项目和可信补丁。
2. **为什么 40/40 仍要做新题？** [旧 15 题](V3_CASEBOOK.md#旧新增)已用于分析 v2 的失败。冻结求解器后才创建的 30 个项目里，v3 在三轮内修好 3 个，27 个曾回归。能否说出一次失败的具体业务约束？
3. **为什么能编译也不一定能修好？** 在[四协议看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4)里，从结构化函数体切到 v4，编译通过从 26/90 到 34/90，进入测试都只有 16/30，修通都为 0/30。点开 [051](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4&case=051)，指出两项修好却回滚的原因。再用 [QuixBugs 的 `wrap` 反例](TRANSFER_RESULTS.md#原测试不足以排除不收敛)解释补验的价值。

讲完对照[面试手册](INTERVIEW_PLAYBOOK.md#追问与现场回答)，用自己刚看到的报错或 Diff 回答一次追问。
