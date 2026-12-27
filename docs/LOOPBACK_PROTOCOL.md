# 本机代码模型补充实验约定

这项实验在确定性 v3 主评测完成、30 题的首次结果已知之后提出。它属于探索性对照，不能代替冻结后首次 3/30 的成绩。新增模块在求解器保护目录以外，冻结前端点协议、提案次数、原始源码、测试和题目保持不变。补充实验在首次向本机模型发出题目前固定两个条件，之后不得根据题目修改候选、系统提示或转换规则。

## 输入与计算预算

- 依次在 041–070 全部项目上运行两种方式。使用 [Qwen 官方 GGUF](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/tree/13fb94bfda8c8cf22497dc57b78f391a9acb426a) 的单文件 Q4_K_M，文件名为 `qwen2.5-coder-7b-instruct-q4_k_m.gguf`，SHA-256 为 `509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c`。本次从 [Qwen 官方 ModelScope 仓库](https://modelscope.cn/models/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/files) 获取相同摘要的文件。使用 [llama.cpp b13731](https://github.com/ggml-org/llama.cpp/releases/tag/b13731) 的 Windows Vulkan 构建。
- 模型仅在回环地址运行。每次只发送当前项目原来的英文报告、当前 v3 检索上下文与上一轮的反馈，沿用冻结的 `remote.complete`。无解题示例、标签、项目外用例或标准答案。项目间不共享会话，不训练权重。温度 0，每个回答最多 2048 个生成 token，最多三轮。首次通过即停。每次验证仍限时 30 秒。
- **native** 使用求解器原有系统消息，直接请求 Unified Diff。沿用原引擎去除顶层补丁围栏的行为。空回答按格式错误计一次。
- **function** 只改变系统消息与返回格式，保持用户证据不变。模型输出一个完整函数。适配器比对 AST 签名、装饰器和同步或异步类型，要求唯一匹配原片段。仅恢复方法缩进，使用文本差异算法计算改动和文件坐标。没有匹配、语法错误、签名变更或内容不变均产生不可应用的状态标记，占一次提案。禁止二次请求以修复格式。
- 进入模型请求时使用相同的生产片段预算。重试的目标与反馈会因上一轮结果而异。两者改变了输出指令和表示方式，差值不能全归于行号计算。模型生成与硬件、推理版本有关，不保证跨设备逐字相同。

## 审批、核验与复现

候选在独立临时副本中先检查能否应用，不执行代码，不将结果反馈给模型。预检不适用的候选仍由原补丁校验器正式拦截。其余候选由执行本次实验的 Codex 逐份审阅操作范围和风险，按 SHA-256 放行或拒绝，不许改写提案或根据预期得分拒绝。拒绝计未通过。模型传输与环境故障单独报告，完整完成的项目按实验摘要保存在本地，断点恢复时不重抽。所有成功补丁在两组完成后另行运行补充验收。

在可信隔离环境下启动本机模型。以下命令省略密钥值，密钥文件只在本机保存，每行一个。用相同的值设置运行评测进程的 `REPOPILOT_LOOPBACK_KEY` 环境变量。按实际设备调整 Vulkan 设备名。

```powershell
llama-server.exe -m $ModelFile --alias qwen2.5-coder-7b-instruct-q4_k_m --host 127.0.0.1 --port 18413 --api-key-file $KeyFile --offline --no-ui --no-slots --no-agent --parallel 1 --ctx-size 8192 --seed 0 --device Vulkan0 --gpu-layers 99 --flash-attn on --cache-ram 0 --no-cache-prompt --threads 4
python -m backend.benchmark.loopback_study --model-file $ModelFile --workers 2
```

默认检查目录为 `.local/loopback/review/`。逐份阅读 `*.patch`，确认文件摘要与文件名匹配后，将摘要写到同名的 `.approve` 或 `.reject` 文件。审批与模型请求隔离。不要自动批准未知来源的代码。普通用户无需下载模型即可复核主评测和浏览公开证据。
