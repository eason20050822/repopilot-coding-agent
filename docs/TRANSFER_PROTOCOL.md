# 跨来源检查约定 · QuixBugs

22 个外部程序用来检查迁移到另一种项目结构后会发生什么。这批程序在网络上长期公开，可能被模型见过。它们与 30 个冻结后自建项目独立计分，不能增加盲测样本量，也不代表完整的 QuixBugs 分数。

## 输入和计分

在 [QuixBugs 固定提交](https://github.com/jkoppel/QuixBugs/tree/4257f44b0ff1181dedaedee6a447e133219fcebf) 中，仅选择具有官方 JSON 输入表、每一行参数中至少有一个列表或字符串的 Python 项目。选择只看输入类型，保留所有入选程序。排除无 JSON 表的图与节点结构、只有标量数字输入的表。按文件名排序，共 22 个程序、168 项测试。上游测试保留默认的慢用例跳过规则。输入和许可文件共 78 份，按求解器清单的同一规则计算 SHA-256，固定为 `f06232bbb1d5e569aa7f31803dc14d855c24a4a6e3c0fee4cd13ac8cfeb56612`。

每项独立组成临时项目。复制上游的故障程序、同名测试、对应 JSON、数据加载工具和测试配置。为使现有索引过滤器排除测试工具，将 python_testcases 目录改名为 tests，相对层次不变。绝不复制参考修复。统一使用生产文件中独立的英语功能说明和一条固定修复请求。功能说明可能含上游公开示例。求解器不直接读取测试正文、JSON 输出或参考实现。

部分程序本身含不收敛的循环。为避免单个用例阻塞整个基线，在 conftest 中追加相同的行事件保护。CPython 3.12 下通过 sys.monitoring 限制每条用例最多执行一百万次生产行事件，超限抛出运行错误，保留其他用例的成败与原判定。测试文件、加载器、生产代码和断言保持上游原样。每次 pytest 仍限时 30 秒。报告按项目计分，基线全过记 clean，不能算修复成功。成功时必须覆盖所有基线未跳过的测试，原来跳过的列表也必须相同。

比较 v2、v3 本地完整流程和 [v3 配合结构化函数体适配器](STRUCTURED_PROTOCOL.md)。均使用 LangGraph，最多三次提案，成功即停。保持已冻结的求解器、模型权重及适配方式。先测原始项目，固定跨来源实验代码后才跑三组。已有的完整项目不得重新抽取模型回答。可应用的模型提案先按摘要逐份审阅，拒绝计失败。模型数据不得作为本地引擎的输入。只发布上游提交、运行清单、用例状态、补丁与模型输入输出摘要、方法和轮数等记录，不发布模型权重。

## 复跑

使用项目依赖及 CPython 3.12。在仓库根目录检出上游，检查源码后复现。保留上游[许可](https://github.com/jkoppel/QuixBugs/blob/4257f44b0ff1181dedaedee6a447e133219fcebf/LICENSE)。下列核对命令只复跑确定性的两组。加上模型实验要有同一本机服务及密钥，移除 `--check` 后另加 `--model-file $ModelFile --output .local/transfer-replica`，逐份检查其 review 目录，按[既有协议](LOOPBACK_PROTOCOL.md)审批。

```powershell
git clone --no-checkout https://github.com/jkoppel/QuixBugs.git .local/QuixBugs
git -C .local/QuixBugs checkout 4257f44b0ff1181dedaedee6a447e133219fcebf -- LICENSE conftest.py python_programs python_testcases json_testcases
python -m backend.benchmark.transfer --source .local/QuixBugs --baseline
python -m backend.benchmark.transfer --source .local/QuixBugs --check
```
