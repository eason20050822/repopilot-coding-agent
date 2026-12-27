# RepoPilot Agent

[修复工作台](https://eason20050822.github.io/repopilot-coding-agent/) · [调用图谱](https://eason20050822.github.io/repopilot-coding-agent/#/graph) · [评测看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval) · [MCP 工具](https://eason20050822.github.io/repopilot-coding-agent/#/tools) · [构建与部署](https://github.com/eason20050822/repopilot-coding-agent/actions/workflows/deploy-pages.yml)

给定一个可信的 Python 项目和一条故障描述，RepoPilot 用 LangGraph 复现失败，结合 AST 与 BM25 定位，生成最小 Unified Diff，在临时副本里编译并运行 pytest。若已有测试转红，它会记录回归、撤销修改、重新检索。**成功后交付补丁，原项目保持原样。**

[![修复工作台与补丁验证记录](docs/assets/workbench.png)](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3)

## 用一分钟检查修复能力

1. 在 [026 的版本对照](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v2&case=026)展开「逐题诊断」。v2 找到对的函数，三次都改错操作。v3 从正负事件推导出同一时刻的排序规则。这题已参与 v3 的开发。
2. 打开 [034 的修复记录](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3)。检查第一轮回归，再看第二轮为什么要同时保护缓存回写和任务清理。可以打开「人工审批」逐轮决定是否继续。
3. 查看[冻结后盲测](https://eason20050822.github.io/repopilot-coding-agent/#/eval)。新题中有 [043 的成功迁移](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=043)，也有 [054 的部分进展](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=054)。减少失败数量仍记为失败，工作区会回滚。

公开页面收录 70 个自建项目、三个版本的 210 份完整流程实测轨迹，以及三种策略共 630 份结果。回放审批只控制进度。执行新任务或调用工具需要本机服务。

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

当项目路径里有 `#` 或 `?` 时，请用上述启动脚本。它会为 Vite 临时创建不含这些字符的目录链接，结束后移除链接。直接运行开发服务器可能把路径的一部分当成网址片段。运行时检查同时验证 Vite 客户端和转换后的应用入口。

本机打开 [127.0.0.1:5173](http://127.0.0.1:5173/)，从右上角「离线回放」进入「检测服务」，选择「本地规则引擎」，再点「运行修复」。[FastAPI 接口页](http://127.0.0.1:8765/docs)公开请求字段。后端只监听本机回环地址。

也可在安装后直接使用命令行。以下示例会在每轮验证前要求确认，只在修复通过后写出新文件。

```powershell
.\.venv\Scripts\python.exe -m backend --list
.\.venv\Scripts\python.exe -m backend --case 034 --version v3 --review --patch review.patch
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

默认使用确定性的本地规则引擎。远程模型需接受 Bearer、`temperature=0` 和 `max_tokens=2048`，并通过 `choices[0].message.content` 返回 Unified Diff。显式选择远程模式后，问题、检索片段和重试反馈会发送给配置的服务。请先确认源码可外发，并审阅生成的代码。[本地 HTTP 集成测试](tests/test_model_loopback.py)验证了双轮修复、审批和 HTTP 429 错误处理。未逐家实测商业服务。主评测只使用本地确定性引擎。另设[本机模型补充实验](docs/LOOPBACK_PROTOCOL.md)，分开计分。

**仅用于可信项目、可信补丁和可信客户端。** 临时副本、精确路径校验、固定 pytest 入口、环境剥离、Python 审计钩子和超时清理可以减少误操作。它们无法提供虚拟机级的恶意代码隔离，也不限制全部读取、内存和原生代码行为。日志、Diff 和本机任务历史可能包含源码，保存在忽略提交的 `.local/` 下。不要将服务暴露到公网。

## v3 实测与泛化边界

**先看新题。** 冻结后新写且全部纳入的 30 个项目中，v3 在三次提案内修好 **3/30**，v2 修好 **1/30**。新增通过 043 和 056，两版都能修好 047。三题都通过额外验收。样本小、部分机制相近，配对检验 p = 0.50，无法确认稳定优势。自建工程不能代表官方 SWE-bench 或生产项目。

|项目范围|v1 三轮内通过|v2 三轮内通过|v3 首轮通过|v3 三轮内通过|v3 曾回归|
|---|---:|---:|---:|---:|---:|
|冻结后盲测 041–070|0/30|1/30|2/30|3/30|27/30|
|旧新增 026–040|0/15|1/15|14/15|15/15|1/15|
|首批 001–025|11/25|25/25|24/25|25/25|0/25|

旧新增题的 v2 失败分三类。7 题改到了参考函数但操作不对，5 题只改了其他位置，2 题没有候选。15 题都曾检索到参考函数。v3 增加生产行覆盖信息、变量与调用关系摘要、具有前置条件的多处 AST 编辑，以及基于已验证进展的组合。候选逻辑不读取题号、参考位置、验收脚本或测试正文。开发时已经分析过旧 15 题，合并首批后的 **40/40 只衡量开发集**。

[![实测评测看板，默认展示冻结后 30 题，含三个版本、回归风险和补充验收](docs/assets/evaluation.png)](https://eason20050822.github.io/repopilot-coding-agent/#/eval)

### 花更多轮重排旧候选就能修好吗

固定实际检索到的代码，重新执行原流程未采用的修改。旧 15 题共 86 份不同补丁，v2 原来试了 34 份，另外 52 份全失败。只有已通过的 033 能修好。新盲测同样检查了 242 份 v3 候选，额外 172 份中只有 [061 的一份补丁](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=061)通过原测试，两项补充验收却都失败。看板里展开「候选复核」能看到逐份改动、排名和测试结果。这个诊断不改变正式计分，也没有穷举其他检索路径。

### 哪些变化值得保留

- **关系摘要有可追踪的贡献。** 移除静态关系摘要后，盲测失去 043 和 056。移除行覆盖统计没有减少通过题，曾回归的项目从 27 降到 17。
- **增加验证次数有成本。** 盲测里，单轮 AST 和完整流程通过相同三题。前者有 22 次提案、12 题曾回归，后者有 70 次提案、27 题曾回归。回归计入已撤销改动和超时丢失通过项的情况。v3 曾改到 25 个参考函数，仍有 22 题无法正确表达业务约束。
- **对输入的依赖有多大？** 40 道开发题去掉业务提示后 v3 通过 38 题，再改文件、顶层符号和测试函数名后通过 37 题。中文现象描述组与加入口名组均为 40/40。改名保留局部变量和方法名。变体不增加独立题量。
- **通过后再验。** 全部版本和策略的 45 份不同成功补丁均通过项目外补充测试。其中 v3 完整流程的 43 份补丁覆盖 49 个额外检查，修改前失败 47 个，修改后失败 0 个。额外检查只复核成功补丁。

### 接入模型后的表现

主实验完成后，在本机用 Qwen2.5-Coder 7B Q4_K_M 实测三种输出方式，每组都完整跑了新 30 题。直接 Diff、完整函数、结构化函数体分别有 3、1、26 份回答能应用与编译，三组都未修好一个项目。[270 次模型推理和失败原因](docs/LOCAL_MODEL_RESULTS.md)

另取 [QuixBugs 固定提交](https://github.com/jkoppel/QuixBugs/tree/4257f44b0ff1181dedaedee6a447e133219fcebf) 的 22 个公开算法项目，v2、v3 和同一个结构化模型分别通过 3、2、10 个。模型通过的 10 份中，9 份通过新增性质检查。公开数据可能已在训练中出现，这项结果单列。[跨来源结果与反例](docs/TRANSFER_RESULTS.md)

[主报告与全部指标](docs/V3_REPORT.md) · [45 道逐题复盘](docs/V3_CASEBOOK.md) · [冻结协议](docs/V3_PROTOCOL.md) · [原始数据](backend/benchmark/experiments/) · [v1 与 v2 历史报告](docs/SWE_BENCH_REPORT.md)

### 复现评测与测试

主记录来自 CPython 3.11。下列命令中的 `--check` 会重新执行对应实验并核对记录，报告命令则校验从原始数据生成的公开内容。主实验包含 70 项 × 3 版 × 3 策略，共 630 次独立运行和 1,422 次 pytest。可先用 `--version v3 --check` 只复跑 v3。将 `--check` 替换成 `--output .local/my-run` 可另存主实验结果。不加参数将重新写入三版主实验和公开回放。复核历史 40 题用 `--version both --check`。

3.10 至 3.14 上 v3 通过题目一致，解释器之间个别补丁格式或旧版回归明细存在差异。核验器会自动选择相应实测档案。详见[执行账目](docs/V3_REPORT.md#执行账目与复现)。

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m backend.benchmark.register_blind --workers 4
python -m backend.benchmark.run_swe_eval --check --workers 4
python -m backend.benchmark.v3_acceptance --check --workers 4
python -m backend.benchmark.v3_controls --check --workers 4
python -m backend.benchmark.robustness --check --workers 4
python -m backend.benchmark.candidate_audit --check --workers 4
python -m backend.benchmark.candidate_audit --blind --check --workers 4
python -m backend.benchmark.model_report --check
python -m backend.benchmark.v3_report --check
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
- 在 `frontend` 完成构建后运行 `npm run test:replays -- --width 390 --speed 1 --approve`，在同一个手机宽度页面逐轮批准 210 条记录。去掉 `--approve` 可验证自动播放，`--speed` 可选 0.5、1、2、4。测试期间请保留当前 `dist` 内容。
- 默认浏览器为 Chromium。需要跨浏览器检查时，先执行 `npx playwright install firefox webkit`，再运行 `npm run test:replays -- --browser webkit --width 390 --speed 1 --approve` 或 `npm run test:replays -- --browser firefox --width 768 --speed 0.5`。这些是浏览器引擎和视口测试，未覆盖真机输入法与系统浏览器。
- 在 `frontend` 运行 `npm run build:offline` 生成 `standalone/RepoPilot.html`。运行 `npm run test:offline` 可以在断网浏览器中验证静态数据、导航、审批和两种下载。使用 `npm run test:replays -- --offline --width 390 --speed 1 --approve` 可逐轮核对整个单文件。
- 在 `frontend` 运行 `npm run test:matrix` 会启动使用独立数据库的本机服务和 Chromium，逐一选择 70 个项目、三个版本。它会实跑 pytest，下载每轮候选并批准，再核对 SSE 序号、日志结尾、回滚记录和最终结果。只想验证几个项目时，在 PowerShell 里先设置 `$env:REPOPILOT_MATRIX_CASES='021,026,030'`。运行后用 `$env:REPOPILOT_MATRIX_CASES=$null` 恢复完整范围。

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

继续阅读 [逐文件导读与 Mermaid 状态图](docs/ARCHITECTURE_AND_WALKTHROUGH.md) 和 [三套简历写法与面试追问](docs/INTERVIEW_PLAYBOOK.md)。
