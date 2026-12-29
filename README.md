# RepoPilot-Agent

[![CI · 主分支测试与部署](https://img.shields.io/github/actions/workflow/status/eason20050822/repopilot-coding-agent/deploy-pages.yml?branch=main&label=CI&logo=githubactions&logoColor=white)](https://github.com/eason20050822/repopilot-coding-agent/actions/workflows/deploy-pages.yml) [![GitHub Pages](https://img.shields.io/github/deployments/eason20050822/repopilot-coding-agent/github-pages?label=Pages&logo=github)](https://eason20050822.github.io/repopilot-coding-agent/) [![MIT License](https://img.shields.io/badge/License-MIT-17866B)](LICENSE)

**[在线 Demo](https://eason20050822.github.io/repopilot-coding-agent/)** · **[离线单文件包](https://eason20050822.github.io/repopilot-coding-agent/RepoPilot.html)** · [评测看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval) · [文档](docs/README.md)

给出一个可信的 Python 项目和一条故障描述，RepoPilot 会复现失败、定位代码、生成 Unified Diff，并用 pytest 检查补丁有没有破坏原有行为。[在本机运行](#quickstart)

1. **LangGraph 编排修复与回滚。** 可开启逐轮人工审批。补丁只写入临时副本，验证失败就撤销，成功后交付 Diff，原仓保持不变。[看一次真实回滚](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3)
2. **用 FastMCP 注册 6 个工具。** 支持标准 MCP 的 stdio 与 Streamable HTTP 两种传输。读代码、应用补丁、跑测试时，可用修订号防止过期写入。[查看工具与参数](https://eason20050822.github.io/repopilot-coding-agent/#/tools)
3. **开发集修复从 v2 的 26/40 提升到 v3 的 40/40。** 用 AST、调用图和行覆盖定位，再分析变量关系，一次修改多处代码。先[冻结引擎](https://github.com/eason20050822/repopilot-coding-agent/tree/v3-solver-freeze)，再编写并[封存 30 道盲测题](https://github.com/eason20050822/repopilot-coding-agent/tree/v3-blind-seal)。
4. **用同一份 Qwen2.5-Coder 7B 实测四种协议。** 每组 90 次回答，直接 Diff、单函数、结构化函数体与 v4 行级编辑分别有 **3、1、26、34** 次生成可应用且能编译的补丁。在 [QuixBugs 复测](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs)中，后两组分别修通 10/22、4/22。[打开四协议漏斗](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4)

## 冻结后，哪些修复能迁移？

[完整流程](docs/V3_REPORT.md)使用本地确定性引擎。每题最多验证三轮。补丁必须通过原测试，且不能丢失原先通过的用例。**在冻结后创建的新题上，v3 修好 3/30，v2 修好 1/30。**

| 三轮内修好 | v1 | v2 | v3 | v3 首轮通过 | v3 曾回归 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 盲测 041–070 | 0/30 | 1/30 | **3/30** | 2/30 | 27/30 |
| 开发集 001–040 | 11/40 | 26/40 | **40/40** | 38/40 | 1/40 |

v3 多修好的两题是 [043](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=043) 和 [056](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=056)，两版都能修好 047。三份成功补丁均通过额外验收。30 题全部计分，回归包含已撤销的改动。部分题目机制相近，配对检验 p = 0.50，尚不能确认稳定优势。这些自建小项目的分数不能外推到官方 SWE-bench 或生产仓库。

**模型实验单独计分。** 在已揭晓结果的 30 题上，四种协议都修好 **0/30**。v4 有 16 题进入 pytest，34 份能运行的补丁中有 25 份引发回归。[051](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4&case=051) 甚至修好了所有原失败项，却破坏了旧测试。[查看 360 次实测与逐题分析](docs/LOCAL_MODEL_RESULTS.md)

## 一分钟看完一次回滚

打开 [034 的修复工作台](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3)，点击「回放修复」。旧请求来晚了，它还能清掉新请求留下的记录吗？

[![034 的第二轮补丁同时保护缓存写入和任务清理，右侧终端显示 6 项通过](docs/assets/workbench.png)](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3)

- 切到「第 1 轮」，看原先通过的测试为什么失败。再切回「第 2 轮」，对照两个身份检查。只有当前登记的请求，才能写入缓存和清除任务记录。
- 看 [026 的版本对照](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v2&case=026)。v2 找到了正确函数，却一直在改区间端点。v3 让同一时刻先归还再取件。这题已参与 v3 开发。
- 打开[盲测 054](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=054)，看失败数减少后为什么仍要回滚。[调用图谱](https://eason20050822.github.io/repopilot-coding-agent/#/graph)可以继续追查函数之间的关系。

线上和离线演示都使用实测记录，审批只控制回放进度。运行新任务或调用工具需要本机服务。**断网演示**可右键另存[单文件包](https://eason20050822.github.io/repopilot-coding-agent/RepoPilot.html)，或在工作台「连接设置」点「保存离线演示」。双击文件即可查看四个页面、检索中英文题面、逐轮审批和下载补丁。字体、第三方许可和 210 条完整轨迹都在文件内。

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

**只在可信项目上运行，先审查补丁。** pytest 会执行项目代码。工作副本和超时清理能减少误操作，无法提供虚拟机级隔离。服务仅供本机可信客户端使用，日志和 Diff 可能包含源码。

<details>
<summary>命令行审批、导出补丁与特殊路径</summary>

也可在安装后直接使用命令行。第二条命令要求逐轮审批，修复通过后才会写出新文件。

```powershell
.\.venv\Scripts\python.exe -m backend --list
.\.venv\Scripts\python.exe -m backend --case 034 --version v3 --review --patch review.patch
.\.venv\Scripts\python.exe -m backend --case 005 --version v1 --runner python --verbose
```

导出后可以在目标项目的干净工作树中先执行 `git apply --check <补丁路径>`，再审阅改动。自定义目录导出的成功补丁保留 UTF-8 BOM 和原来的换行符。工作台允许下载某一轮的候选供分析，请核对该轮是否通过测试。

当项目路径里有 `#` 或 `?` 时，请用上述启动脚本。它会为 Vite 临时创建不含这些字符的目录链接，结束后移除链接。直接运行开发服务器可能把路径的一部分当成网址片段。运行时检查同时验证 Vite 客户端和转换后的应用入口。

</details>

<details>
<summary>接入自己的仓库或模型 · 环境变量、数据外发与测试范围</summary>

首次使用时复制 [环境变量示例](.env.example) 为 `.env`，只填需要的项，并重启服务。

|变量|用途|
|---|---|
|`REPOPILOT_TRUSTED_REPOS`|受信任目录的完整绝对路径，以分号分隔。选择其中一个目录并描述故障，测试依赖需要预先装入 .venv。|
|`REPOPILOT_BASE_URL`|兼容 Chat Completions 的 API 根地址，包含供应商要求的版本路径。客户端会追加 `/chat/completions`。|
|`REPOPILOT_API_KEY`、`REPOPILOT_MODEL`|仅在服务端配置。可接 DeepSeek、Qwen、GLM、OpenAI 或本机 Ollama 中提供相应兼容接口的模型。|
|`REPOPILOT_MCP_CASE`|MCP 服务独立副本的题号，默认 001。|

**本地项目的验收范围**取决于沙箱实际收集的用例。它从项目根目录读取 `python_files`、`python_classes`、`python_functions` 的简单名称模式，例如 `*_spec.py`。它会加入项目根目录和现有的 `src/`，但忽略项目的 `addopts`、`testpaths`、`pythonpath` 和插件自动加载设置。请在合并补丁前运行项目原有的 CI。[收集规则与复现](docs/ARCHITECTURE_AND_WALKTHROUGH.md#project-tests)

默认使用确定性的本地规则引擎。远程模型需接受 Bearer、`temperature=0` 和 `max_tokens=2048`，并通过 `choices[0].message.content` 返回 Unified Diff。使用远程模式时，问题、检索片段和重试反馈会发送给配置的服务。请先确认源码可外发，并审阅生成的代码。[本地 HTTP 集成测试](tests/test_model_loopback.py)验证了双轮修复、审批和 HTTP 429 错误处理。未逐家实测商业服务。主评测只使用本地确定性引擎。[本机模型补充实验](docs/LOCAL_MODEL_RESULTS.md)单独计分。

服务使用精确路径校验、固定 pytest 入口、环境剥离、Python 审计钩子和超时清理。它们不能完全限制读取、内存和原生代码行为。任务历史保存在忽略提交的 `.local/` 下。请勿将服务暴露到公网。

</details>

## 旧 15 题只过 1 题，为什么能改进？

v2 在 026–040 这批新题里只修好 033。多轮检索已经找到了全部 15 个参考函数。其余 14 题中，**7 题改对了函数却选错操作，5 题只改了别处，2 题没有候选**。把注意力转向变量关系、多处修改和候选验证后，v3 在这批题上通过 15/15。题目已经参与开发，后续另留 30 题检验迁移。

候选生成不读取题号、参考位置、验收脚本或测试正文。移除静态关系摘要，盲测会失去 043 和 056。移除行覆盖后通过数不变，曾回归的项目反而从 27 个降到 17 个。**开发集的提升属于整套改动，不能单独归功于行覆盖。**

[主报告与全部指标](docs/V3_REPORT.md) · [45 道逐题复盘](docs/V3_CASEBOOK.md) · [冻结协议](docs/V3_PROTOCOL.md) · [原始数据](backend/benchmark/experiments/) · [v1 与 v2 历史报告](docs/SWE_BENCH_REPORT.md)

<details>
<summary>展开看板截图、分组明细与未入选候选</summary>

[![实测评测看板，默认展示冻结后 30 题，含三个版本、回归风险和补充验收](docs/assets/evaluation.png)](https://eason20050822.github.io/repopilot-coding-agent/#/eval)

|项目范围|v1 三轮内通过|v2 三轮内通过|v3 首轮通过|v3 三轮内通过|v3 曾回归|
|---|---:|---:|---:|---:|---:|
|冻结后盲测 041–070|0/30|1/30|2/30|3/30|27/30|
|旧新增 026–040|0/15|1/15|14/15|15/15|1/15|
|首批 001–025|11/25|25/25|24/25|25/25|0/25|

### 多试几轮旧候选能修好吗？

固定实际检索到的代码，重新执行原流程未采用的修改。旧 15 题共 86 份不同补丁，v2 原来试了 34 份，另外 52 份全失败。只有已通过的 033 能修好。新盲测同样检查了 242 份 v3 候选，额外 172 份中只有 [061 的一份补丁](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=061)通过原测试，两项补充验收却都失败。看板里展开「候选复核」能看到逐份改动、排名和测试结果。这个诊断不改变正式计分，也没有穷举其他检索路径。

</details>

<details>
<summary>查看验证次数、输入变体和补充验收</summary>

- **多轮验证的代价。** 盲测里，单轮 AST 和完整流程通过相同三题。前者有 22 次提案、12 题曾回归，后者有 70 次提案、27 题曾回归。回归计入已撤销改动和超时丢失通过项的情况。v3 曾改到 25 个参考函数，仍有 22 题无法正确表达业务约束。
- **输入变化的影响。** 40 道开发题去掉业务提示后 v3 通过 38 题，再改文件、顶层符号和测试函数名后通过 37 题。中文现象描述组与加入口名组均为 40/40。改名保留局部变量和方法名。变体不增加独立题量。
- **通过后再验。** 全部版本和策略的 45 份不同成功补丁均通过项目外补充测试。其中 v3 完整流程的 43 份补丁覆盖 49 个额外检查，修改前失败 47 个，修改后失败 0 个。额外检查只复核成功补丁。

</details>

<details>
<summary>查看本机 Qwen2.5-Coder 与 QuixBugs 的分组结果</summary>

[![四协议实测看板。行级编辑增加了可运行补丁，进入测试的项目仍为 16 个](docs/assets/v4-harness.png)](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4)

本机使用 Qwen2.5-Coder 7B Instruct Q4_K_M。每题最多三次回答，格式错误也消耗一轮。前两列按模型回答计，后三列按项目计。只有原测试全过的补丁才会触发补验，本组没有胜出补丁。

| 输出协议 | 实际应用 | 编译通过 | 进入测试 | 三轮内修通 | 原测和补验均过 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 直接 Diff | 3/90 | 3/90 | 1/30 | 0/30 | 0/30 |
| 单函数 | 1/90 | 1/90 | 1/30 | 0/30 | 0/30 |
| 结构化函数体 | 26/90 | 26/90 | 16/30 | 0/30 | 0/30 |
| [v4 行级编辑](docs/V4_HARNESS_PROTOCOL.md) | **34/90** | **34/90** | 16/30 | 0/30 | 0/30 |

[复查旧回答](backend/benchmark/v4_history.py)发现，55 次 `invalid` 都是模型在函数体里再包一层同名定义。v4 [先冻结协议](https://github.com/eason20050822/repopilot-coding-agent/tree/v4-harness-protocol)，再让模型针对原版行号改一至两处。预检拦截未定义名称、语法错误和无效改动，失败时反馈具体断言与回归。

编译通过率从 28.9% 升到 37.8%，但两轮实验都只有 16 个项目进入测试，其中仅 7 个重合。v4 有 15 次重复补丁。另有 3 次回答因自动对齐缩进反而不能编译。[看清洗器怎样误伤 064](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=v4&case=064) · [查全部输入、输出和用量](backend/benchmark/experiments/v4_harness.json)

在 [QuixBugs 固定子集](docs/TRANSFER_RESULTS.md)上，v2、v3 分别修好 3/22、2/22。结构化函数体通过原测试 **10/22**，追加验收后 **9/22**。v4 通过原测 **4/22**，4 份全部通过补验。v4 新修好 [mergesort](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=mergesort)，却丢掉函数体协议曾通过的 7 题。上游算法可能已出现在训练数据中，单独计分。

v4 两组共 **148 次真实推理**，输入 150,482、输出 16,999 token。逐轮保留原答、清洗、用量、计时和回滚。用归档重跑全部 52 个基线、63 份进入测试的补丁和 4 组补验，结果一致。在线演示和离线包展示记录，不在浏览器内运行 7B。

</details>

<a id="reproduce"></a>

## 复现与源码

主实验用 70 个项目、3 个版本、3 种策略，执行 **630 次独立运行和 1,422 次 pytest**。在项目根目录可直接核对归档。报告校验和协议测试需要 Node.js 22.12+ 重建 v4 提示，无需模型权重。若要执行已审阅的补丁，见[复验步骤](docs/LOCAL_MODEL_RESULTS.md#用真实-pytest-再跑相同补丁)。

```powershell
.\.venv\Scripts\python.exe -m backend.benchmark.v3_report --check
```

<details>
<summary>复跑原始评测、消融实验和前后端测试</summary>

主记录来自 CPython 3.11。下列命令中的 `--check` 会重新执行对应实验并核对记录，报告命令则校验从原始数据生成的公开内容。可先用 `--version v3 --check` 只复跑 v3。将 `--check` 替换成 `--output .local/my-run` 可另存主实验结果。不加参数将重新写入三版主实验和公开回放。复核历史 40 题用 `--version both --check`。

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
npm ci
npm run typecheck
npm run build
npm run build:offline
npx playwright install --only-shell chromium
npm run test:offline
$env:REPOPILOT_LIVE="1"
npm run test:e2e
```

常规 pytest 只收集 [tests](tests/) 下的工程测试。题库原始代码故意保留缺陷，各题测试在各自临时副本内由评测器运行。Playwright 使用 4173 端口预览生产构建。设置 `REPOPILOT_LIVE=1` 会额外启动临时数据库和测试服务，请先释放 8765 端口。

</details>

<details>
<summary>长时间验证 · 审批超时、移动端回放、跨浏览器与真实服务</summary>

以下耗时检查可以单独运行，常规测试无需等它们结束。

- 在项目根目录运行 `python -m scripts.approval_soak`，通过随机端口实际等待 600 秒，核对两次 SSE 重连、审批超时和过期批准。
- 在 `frontend` 完成构建后运行 `npm run test:replays -- --width 390 --speed 1 --approve`，在同一个手机宽度页面逐轮批准 210 条记录。去掉 `--approve` 可验证自动播放，`--speed` 可选 0.5、1、2、4。测试期间请保留当前 `dist` 内容。
- 默认浏览器为 Chromium。需要跨浏览器检查时，先执行 `npx playwright install firefox webkit`，再运行 `npm run test:replays -- --browser webkit --width 390 --speed 1 --approve` 或 `npm run test:replays -- --browser firefox --width 768 --speed 0.5`。这些是浏览器引擎和视口测试，未覆盖真机输入法与系统浏览器。
- 在 `frontend` 运行 `npm run build:offline` 生成 `standalone/RepoPilot.html`。运行 `npm run test:offline` 可以在断网浏览器中验证静态数据、导航、审批和两种下载。使用 `npm run test:replays -- --offline --width 390 --speed 1 --approve` 可逐轮核对整个单文件。
- 在 `frontend` 运行 `npm run test:matrix` 会启动使用独立数据库的本机服务和 Chromium，逐一选择 70 个项目、三个版本。它会实跑 pytest，下载每轮候选并批准，再核对 SSE 序号、日志结尾、回滚记录和最终结果。只想验证几个项目时，在 PowerShell 里先设置 `$env:REPOPILOT_MATRIX_CASES='021,026,030'`。运行后用 `$env:REPOPILOT_MATRIX_CASES=$null` 恢复完整范围。

</details>

<details>
<summary>源码入口 · 从状态图跟到 MCP、API 和控制台</summary>

|入口|要解决的问题|
|---|---|
|[状态图](backend/graph/runner.py) · [节点](backend/graph/nodes.py)|LangGraph 和 Python 如何共用一套转移规则，如何阻止无限重试|
|[索引](backend/indexer/) · [候选引擎](backend/engine/)|如何从符号和栈帧定位，怎样生成小范围修改|
|[v4 协议](backend/engine/v4/protocol.mjs) · [行级编辑](backend/harness_v4/edits.py) · [压缩反馈](backend/harness_v4/feedback.py)|如何把 7B 的回答变成可验证补丁，怎样区分定位、格式和行为错误|
|[沙箱](backend/sandbox/) · [精确补丁](backend/sandbox/patch.py)|怎样检查行号偏移、歧义、路径和回滚前置条件|
|[FastAPI](backend/api.py) · [任务服务](backend/service.py) · [SQLite](backend/history.py)|怎样等待审批、重连 SSE、查看每轮结果|
|[MCP 注册表](backend/mcp_server/registry.py)|如何通过 `python -m backend.mcp_server --case 001` 接入 stdio 或访问 `http://127.0.0.1:8765/mcp/`|
|[控制台](frontend/src/) · [部署工作流](.github/workflows/deploy-pages.yml)|如何让录制与实时运行共用事件模型，并且只发布静态前端|

MCP 和状态图直接复用索引、补丁及测试模块。MCP 的六个工具在单独的副本上运行，支持按修订号拒绝过期调用。工作台任务各有自己的临时副本，互不写入。

</details>

[文档导航](docs/README.md) · [三天读懂 6 个源码文件](docs/STUDY_PLAN_3DAYS.md) · [架构与逐文件导读](docs/ARCHITECTURE_AND_WALKTHROUGH.md) · [面试手册](docs/INTERVIEW_PLAYBOOK.md) · [MIT 许可证](LICENSE)

## AI Agent 全栈作品集矩阵

| GitHub 仓库 | 方向 | Pages 演示 | 可以现场验证的问题 |
| --- | --- | --- | --- |
| [RepoPilot-Agent](https://github.com/eason20050822/repopilot-coding-agent) | 代码修复与回归测试 | [修复工作台](https://eason20050822.github.io/repopilot-coding-agent/) | 补丁让原有测试失败时，系统如何撤销它？ |
| [AgentKernel-OS](https://github.com/eason20050822/agentkernel-os) | 多智能体运行时与调度 | [内核控制台](https://eason20050822.github.io/agentkernel-os/) | 进程中断后，哪些调用可以复用已提交的回执？ |
| [DeepResearch Studio](https://github.com/eason20050822/deepresearch-agent-studio) | 并行研究与证据核查 | [研究工作台](https://eason20050822.github.io/deepresearch-agent-studio/) | 引文年份与问题不符时，系统如何发现并补查？ |
| [DataOps-GuardAgent](https://github.com/eason20050822/dataops-guard-agent) | 自然语言问数与只读 SQL | [智能问数](https://eason20050822.github.io/dataops-guard-agent/) | 实付额上涨，净 GMV 为什么反而下降？ |
