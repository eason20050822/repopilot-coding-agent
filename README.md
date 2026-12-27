# RepoPilot Agent

[修复工作台](https://eason20050822.github.io/repopilot-coding-agent/) · [调用图谱](https://eason20050822.github.io/repopilot-coding-agent/#/graph) · [评测看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval) · [MCP 工具](https://eason20050822.github.io/repopilot-coding-agent/#/tools) · [构建与部署](https://github.com/eason20050822/repopilot-coding-agent/actions/workflows/deploy-pages.yml)

给定一个可信的 Python 项目和一条故障描述，RepoPilot 用 LangGraph 复现失败，结合 AST 与 BM25 定位，生成最小 Unified Diff，在临时副本里编译并运行 pytest。若已有测试转红，它会记录回归、撤销修改、重新检索。**成功后交付补丁，原项目保持原样。**

[![工作台实拍。第 021 题第二轮将结束时间判断从大于改为大于等于，右侧七项验证全部通过](docs/assets/workbench.png)](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=021&version=v2)

## 用一分钟看懂一次修复

1. 打开 [021 的 v1 记录](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=021&version=v1)。站台换班时，旧列车和新列车同时出现在屏幕上。点「第 1 轮」检查误改的时间段校验，再点「反思」查看变红的测试。
2. 切到 [同题 v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=021&version=v2)。这次直接定位到 `Slot.visible`。第一轮误改起点，第二轮改对结束端点。打开「人工审批」再回放，可逐轮批准或拒绝。
3. 试试 [026 的失败记录](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=026&version=v2)。它找到了正确函数，却没有合成正确排序键。到[看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval)切换「开发题」和「新增题」，看看这个差距有多大。

公开页面读取两版共 80 份实测轨迹，无需后端、密钥或浏览器扩展。回放审批只控制进度。要执行新任务或调用工具，请启动本机服务。

**面试现场没有网络时**，提前在[在线工作台](https://eason20050822.github.io/repopilot-coding-agent/)打开右上角「连接设置」，点「保存离线演示」。将下载的 `RepoPilot.html` 单独复制到其他电脑，双击即可查看四个页面、搜索中英文题面、逐轮审查和下载补丁。文件包含前端、字体、第三方许可和静态记录，不读取本机 API 或项目文件。

<a id="quickstart"></a>
## 在本机运行

需要 Python 3.10+、Node.js 22.12+（推荐 24）和 npm。工程测试已覆盖 Python 3.10 至 3.14，复现归档数据建议使用 3.11。在 Windows PowerShell 中运行以下命令。

```powershell
git clone https://github.com/eason20050822/repopilot-coding-agent.git
cd repopilot-coding-agent
.\start_local.ps1
```

macOS 或 Linux 可运行 `python3 scripts/start_local.py`。首次启动安装依赖，此后可用 `.\start_local.ps1 -Offline`。只检测依赖与端口用 `-CheckOnly`，自动启停并检查 HTTP 用 `-SmokeTest`。按 Ctrl+C 停止服务。

本机打开 [127.0.0.1:5173](http://127.0.0.1:5173/)，从右上角「离线回放」进入「检测服务」，选择「本地规则引擎」，再点「运行修复」。[FastAPI 接口页](http://127.0.0.1:8765/docs)公开请求字段。后端只监听本机回环地址。

也可在安装后直接使用命令行。以下示例会在每轮验证前要求确认，只在修复通过后写出新文件。

```powershell
.\.venv\Scripts\python.exe -m backend --list
.\.venv\Scripts\python.exe -m backend --case 021 --review --patch review.patch
.\.venv\Scripts\python.exe -m backend --case 005 --version v1 --runner python --verbose
```

导出后可以在目标项目的干净工作树中先执行 `git apply --check <补丁路径>`，再审阅改动。自定义目录导出的成功补丁保留 UTF-8 BOM 和原来的换行符。工作台允许下载某一轮的候选供分析，请核对该轮是否通过测试。

### 自己的仓库与模型

首次使用时复制 [环境变量示例](.env.example) 为 `.env`，只填需要的项，并重启服务。

|变量|用途|
|---|---|
|`REPOPILOT_TRUSTED_REPOS`|受信任目录的完整绝对路径，以分号分隔。选择其中一个目录并描述故障，测试依赖需要预先装入 .venv。|
|`REPOPILOT_BASE_URL`|兼容 Chat Completions 的 API 根地址，包含供应商要求的版本路径。客户端会追加 `/chat/completions`。|
|`REPOPILOT_API_KEY`、`REPOPILOT_MODEL`|仅在服务端配置。可接 DeepSeek、Qwen、GLM、OpenAI 或本机 Ollama 中提供相应兼容接口的模型。|
|`REPOPILOT_MCP_CASE`|MCP 服务独立副本的题号，默认 001。|

**本地项目的验收范围**取决于沙箱实际收集的用例。它从项目根目录读取 `python_files`、`python_classes`、`python_functions` 的简单名称模式，例如 `*_spec.py`。它会加入项目根目录和现有的 `src/`，但忽略项目的 `addopts`、`testpaths`、`pythonpath` 和插件自动加载设置。请在合并补丁前运行项目原有的 CI。[收集规则与复现](docs/ARCHITECTURE_AND_WALKTHROUGH.md#project-tests)

默认使用确定性的本地规则引擎。远程模型需接受 Bearer、`temperature=0` 和 `max_tokens=2048`，并通过 `choices[0].message.content` 返回 Unified Diff。显式选择远程模式后，问题、检索片段和重试反馈会发送给配置的服务。请先确认源码可外发，并审阅生成的代码。[本地 HTTP 集成测试](tests/test_model_loopback.py)验证了双轮修复、审批和 HTTP 429 错误处理。未逐家实测商业服务，评测成绩全部来自本地模式。

**仅用于可信项目、可信补丁和可信客户端。** 临时副本、精确路径校验、固定 pytest 入口、环境剥离、Python 审计钩子和超时清理可以减少误操作。它们无法提供虚拟机级的恶意代码隔离，也不限制全部读取、内存和原生代码行为。日志、Diff 和本机任务历史可能包含源码，保存在忽略提交的 `.local/` 下。不要将服务暴露到公网。

## 实测效果

在 40 个自建微型 Python 项目上，每组都执行独立基线与真实 pytest。每题最多 3 轮。Pass@3 表示三轮内有一次通过全部验收且保留原有通过项。单轮策略不重试。

|版本与策略|首轮通过|三轮内通过|至少一次引入回归|
|---|---:|---:|---:|
|v1 完整流程|3 / 40|11 / 40|37 / 40|
|v2 单文件|4 / 40|4 / 40|23 / 40|
|v2 单轮 AST|17 / 40|17 / 40|14 / 40|
|v2 完整流程|18 / 40|26 / 40|18 / 40|

**分组比总分更重要。** v2 在参与调优的 25 题上全部通过，算法固定后独立新增的 15 题仅通过 1 题。总体 Pass@3 从 27.5% 提升到 65.0%。这个数字描述当前题库，无法代表官方 SWE-bench 或通用修复能力。自愈能撤销错误补丁，但需要合适的候选才能修好问题。

[![实测评测看板，含版本对比、按轮累计通过率和逐题补丁](docs/assets/evaluation.png)](https://eason20050822.github.io/repopilot-coding-agent/#/eval)

把各策略通过的补丁按题号和内容去重后，共有 26 份。依据原项目接口另写的 31 条用例在原代码中有 30 条失败，套用归档补丁后 31 条全部通过。补充验收只复查已有成功记录，不能用来推算新题通过率。

在[评测看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval)切换到「新增题」，展开「故障定位」。v2 的 15 题都至少有一次把参考函数放进上下文，8 题生成过针对该函数的候选，只有 1 题通过。打开 026 可以看到三次检索的实际顺序，理解为何定位到函数仍可能改错条件。[位置标注](backend/benchmark/locations/)仅在运行结束后参与统计。

[完整报告与五个失败复盘](docs/SWE_BENCH_REPORT.md) · [逐轮原始数据](backend/benchmark/results.json) · [六组对照记录](backend/benchmark/controls.json) · [补充验收](backend/benchmark/acceptance.json)

**中文报障里需要写函数名吗？** 我们在同一批项目上另跑了 160 组[配对实验](backend/benchmark/issue_variants.json)。v2 只看中文现象和加上入口名时都通过 22/40，但有 2 题从失败转为成功，另有 2 题从成功转为失败。工作台的「问题描述」可对照中文转述与英文原题，项目选择器和看板都支持中文内容检索。内置回放与默认修复仍使用英文原题。

### 复现评测与测试

激活项目虚拟环境后运行以下命令。直接运行不带参数的评测命令会更新结果、报告及前端回放。加入 `--check` 可重新执行并比对已有数据。单版本试验默认单独写到 `.local/v1` 或 `.local/v2`。

公开看板使用 Python 3.11 的记录。3.10 至 3.13 可逐项复现。3.14 的延迟注解求值会改变两道题的回归记录，主实验与消融的 `--check` 会自动选择[单独的实测参考](backend/benchmark/references/3.14/)。两套记录的补丁和最终通过率一致。自行归档时，可给主实验与消融命令依次加上同样的 `--output .local/my-run`，把结果保留在独立目录。

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m backend.benchmark.run_swe_eval --check
python -m backend.benchmark.controls --check
python -m backend.benchmark.issue_variants --check
python -m backend.benchmark.verify_patches --check
python -m ruff check backend scripts tests
cd frontend
npm run typecheck
npm run build
npx playwright install --only-shell chromium
$env:REPOPILOT_LIVE="1"
npm run test:e2e
```

常规 pytest 只收集 [tests](tests/) 下的工程测试。题库原始代码故意保留缺陷，各题测试在各自临时副本内由评测器运行。Playwright 使用 4173 端口预览生产构建。设置 `REPOPILOT_LIVE=1` 会额外启动临时数据库和测试服务，请先释放 8765 端口。

以下耗时检查可以单独运行，常规测试无需等它们结束。

- 在项目根目录运行 `python -m scripts.approval_soak`，通过随机端口实际等待 600 秒，核对两次 SSE 重连、审批超时和过期批准。
- 在 `frontend` 完成构建后运行 `npm run test:replays -- --width 390 --speed 1 --approve`，在同一个手机宽度页面逐轮批准 80 条记录。去掉 `--approve` 可验证自动播放，`--speed` 可选 0.5、1、2、4。测试期间请保留当前 `dist` 内容。
- 默认浏览器为 Chromium。需要跨浏览器检查时，先执行 `npx playwright install firefox webkit`，再运行 `npm run test:replays -- --browser webkit --width 390 --speed 1 --approve` 或 `npm run test:replays -- --browser firefox --width 768 --speed 0.5`。这些是浏览器引擎和视口测试，未覆盖真机输入法与系统浏览器。
- 在 `frontend` 运行 `npm run build:offline` 生成 `standalone/RepoPilot.html`。运行 `npm run test:offline` 可以在断网浏览器中验证静态数据、导航、审批和两种下载。使用 `npm run test:replays -- --offline --width 390 --speed 1 --approve` 可逐轮核对整个单文件。
- 在 `frontend` 运行 `npm run test:matrix` 会启动使用独立数据库的本机服务和 Chromium，逐一选择 40 个项目、两个版本。它会实跑 pytest，下载每轮候选并批准，再核对 SSE 序号、日志结尾、回滚记录和最终结果。只想验证几个项目时，在 PowerShell 里先设置 `$env:REPOPILOT_MATRIX_CASES='021,026,030'`。运行后用 `$env:REPOPILOT_MATRIX_CASES=$null` 恢复完整范围。

## 从源码理解系统

|入口|要解决的问题|
|---|---|
|[状态图](backend/graph/runner.py) · [节点](backend/graph/nodes.py)|LangGraph 和 Python 如何共用一套转移规则，如何阻止无限重试|
|[索引](backend/indexer/) · [候选引擎](backend/engine/)|如何从符号和栈帧定位，怎样生成小范围修改|
|[沙箱](backend/sandbox/) · [精确补丁](backend/sandbox/patch.py)|怎样检查行号偏移、歧义、路径和回滚前置条件|
|[FastAPI](backend/api.py) · [任务服务](backend/service.py) · [SQLite](backend/history.py)|怎样等待审批、重连 SSE、查看每轮结果|
|[MCP 注册表](backend/mcp_server/registry.py)|如何通过 `python -m backend.mcp_server --case 001` 接入 stdio 或访问 `http://127.0.0.1:8765/mcp/`|
|[控制台](frontend/src/) · [部署工作流](.github/workflows/deploy-pages.yml)|如何让录制与实时运行共用事件模型，并且只发布静态前端|

MCP 和状态图直接复用索引、补丁及测试模块。MCP 的六个工具在单独的副本上运行，支持按修订号拒绝过期调用。工作台任务各有自己的临时副本，互不写入。

继续阅读 [逐文件导读与 Mermaid 状态图](docs/ARCHITECTURE_AND_WALKTHROUGH.md) 和 [三套简历写法与 25 道追问](docs/INTERVIEW_PLAYBOOK.md)。
