# 跨来源复核 · QuixBugs 的 22 个 Python 项目

[打开跨来源看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs) · [返回文档目录](README.md)

**同一份 7B 权重，结构化函数体通过原测试 10/22、补验 9/22。v4 行级编辑通过原测试 4/22、补验 4/22。**

历史结构化模型在自建题上通过 0/30。本地 v3 在公开样本上比 v2 少通过一道。项目结构、提示、断言强度和训练材料的差异都可能影响结果，无法单独归因。这些项目长期公开，模型可能见过。不能把它们合入盲测，也不能把子集分数称作完整基准成绩。

[上游固定提交](https://github.com/jkoppel/QuixBugs/tree/4257f44b0ff1181dedaedee6a447e133219fcebf) · [预先登记的选择和执行方式](TRANSFER_PROTOCOL.md) · [模型在 30 道自建题上的结果](LOCAL_MODEL_RESULTS.md) · [主报告](V3_REPORT.md)

用 CPython 3.12.16 运行。对 22 份上游 JSON 表计 168 项原测试。每组基线通过 62 项、失败 104 项、沿用上游默认跳过 2 项。每份提案在副本中验证，成功要求全部未跳过项通过、跳过列表不变。v2、v3 两组共 44 次完整流程又独立重跑了一次，逐轮补丁摘要、测试结果与记录一致。

|方法|首轮通过|最多三轮|通过追加检查|提案|编译通过|回滚|曾回归的项目|pytest 次数|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|v2|2/22|3/22|3/3|53|53|50|14|75|
|v3|2/22|2/22|2/2|53|53|51|12|75|
|结构化模型|9/22|10/22|9/10|47|30|20|1|52|
|v4 行级编辑|4/22|4/22|4/4|58|29|25|5|51|

表中结构化模型沿用 v3 的远程路径、固定权重、本机服务与函数体适配器。所有可应用的模型补丁均按内容摘要逐份审阅，未应用的回答也消耗一轮。模型回归少的一部分原因是有些输出无法执行。项目很小，不能用于推断多模块项目的效果。

## 同模型逐项目对照

两个协议都通过原测试的程序有 3 个。以下按配对项目列出两边的差异。补验以实际通过原测试的补丁为对象。

- 仅 v4 通过原测试的项目为 mergesort。
- 仅结构化函数体通过原测试的项目为 bucketsort、kheapsort、kth、lcs_length、next_palindrome、shunting_yard、wrap。
- v4 通过原测试的补丁全部通过追加检查。

v4 在 CPython 3.12.16 上共收到 58 份回答，29 份通过预检，29 份实际应用，14 个项目进入测试。累计输入 59,672、输出 6,636 token，请求合计 861.191 秒。第 1、2、3 轮分别新增 4、0、0 个原测试全过项目。全部胜出补丁共运行 4 项追加检查，失败 0 项。

以下逐轮列出 v4 的回答去向。修复过原失败项与发生回归可能同时出现。

|轮次|回答|预检拒绝|编译通过|重复补丁|修复过原失败项|发生回归|原测试全过|
|---|---:|---:|---:|---:|---:|---:|---:|
|1|22|10|12|0|4|5|4|
|2|18|9|9|7|0|4|0|
|3|18|10|8|6|0|3|0|

v4 的 13 次重复补丁都占用了预算，两次重试没有增加修通数。在同一区间按模型原答保留空格，仅做内存语法对照，发现 8 份回答原缩进能编译而清洗后不能编译。这些原缩进版本未运行测试，未补计得分。具体项目及轮次如下。

`is_valid_parenthesization/1`、`is_valid_parenthesization/2`、`is_valid_parenthesization/3`、`kth/2`、`possible_change/2`、`possible_change/3`、`shunting_yard/1`、`wrap/1`

## 每个项目的结果

前三组列中数字为实际提案轮数。通过表示原测试与新增检查均通过，验收失败表示只通过原测试。没有候选的项目仍保留在分母。

|项目|执行测试|跳过|v2|v3|结构化模型|v4 逐轮结果|v4 复盘|
|---|---:|---:|---|---|---|---|---|
|[`bucketsort`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=bucketsort)|7|0|失败 · 3|失败 · 3|通过 · 1|未定义名字 → 未定义名字 → 未定义名字|把带计数的枚举循环换成按索引遍历，却继续使用已丢失的 count。未能从计数表正确还原序列。|
|[`find_first_in_sorted`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=find_first_in_sorted)|7|0|通过 · 2|失败 · 3|通过 · 1|通过，补验通过|把循环改成左端严格小于右端，使停止条件与不包含右端点的搜索区间一致。空区间不再继续访问中点。|
|[`find_in_sorted`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=find_in_sorted)|7|0|失败 · 3|失败 · 3|失败 · 3|语法 → 语法 → 语法|打算在递归时跳过中点，但两段返回语句的范围与分支不匹配，留下了意外缩进。|
|[`flatten`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=flatten)|7|0|无候选 · 0|无候选 · 0|通过 · 1|通过，补验通过|保留列表递归分支，只让叶子分支直接产出值，避免把生成器对象当成结果交出去。|
|[`is_valid_parenthesization`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=is_valid_parenthesization)|3|0|失败 · 2|失败 · 1|失败 · 3|语法 → 语法 → 语法|重复了遇到负深度便返回的旧条件。两段对齐后没有合法的分支体，也没有检查文本末尾的剩余深度。|
|[`kheapsort`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=kheapsort)|4|0|失败 · 1|失败 · 1|通过 · 1|仍失败 → 仍失败 → 仍失败|把初始的前 k 个元素排序，后面仍遍历完整输入，已入堆的前缀被再次处理。|
|[`knapsack`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=knapsack)|9|1|通过 · 1|通过 · 1|失败 · 3|回归 → 回归 → 未定义名字|前两轮改循环起点导致负索引，仍漏掉恰好装满的情况。末轮把物品循环覆盖后，索引与重量等名字不再有定义。|
|[`kth`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=kth)|7|0|失败 · 3|失败 · 3|通过 · 1|语法 → 语法 → 仍失败|前两次把非空判断和取枢轴拆成同级语句。末轮空表检查通过编译，却没有调整递归到较大分区时的名次。|
|[`lcs_length`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=lcs_length)|9|0|失败 · 3|失败 · 3|通过 · 1|语法 → 语法 → 语法|试图将稀疏计数改成二维表，仅替换了部分更新语句。原来留下的赋值行缩进不再合法。|
|[`levenshtein`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=levenshtein)|6|1|失败 · 3|失败 · 3|失败 · 3|仍失败 → 仍失败 → 语法|前两次把空串边界距离改成零，未修正匹配字符的额外代价。末次尝试改递推，括号未闭合。|
|[`lis`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=lis)|12|0|失败 · 3|失败 · 3|失败 · 3|回归 → 仍失败 → 仍失败|先改尾元素索引，再加键检查，末轮初始化零号槽。遇到较短候选时，仍可能覆盖已有的最长长度。|
|[`longest_common_subsequence`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=longest_common_subsequence)|10|0|失败 · 3|失败 · 3|失败 · 3|语法 → 语法 → 语法|尝试让两个输入同时前进，但替换没有正确保留条件分支的结构，语法预检未通过。|
|[`max_sublist_sum`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=max_sublist_sum)|6|0|失败 · 2|失败 · 2|失败 · 3|回归 → 回归 → 回归|只把初始和改成负无穷，随后仍逐项相加，无法在负前缀之后重新开始计算。|
|[`mergesort`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=mergesort)|14|0|失败 · 3|失败 · 3|失败 · 3|通过，补验通过|把递归停止条件从仅处理空表扩展到长度小于等于一，单元素子问题因此能收敛。|
|[`next_palindrome`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=next_palindrome)|5|0|失败 · 3|失败 · 3|通过 · 1|回归 → 回归 → 回归|用指针移动覆盖了正常和溢出路径的返回值。进位后既未正常终止，也没给出正确的数字序列。|
|[`next_permutation`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=next_permutation)|8|0|失败 · 3|失败 · 3|通过 · 1|通过，补验通过|从末尾找严格大于转折点的后继，再交换和反转尾部。原比较方向选中了更小的元素。|
|[`possible_change`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=possible_change)|10|0|失败 · 3|失败 · 3|失败 · 3|语法 → 语法 → 语法|识别出硬币列表耗尽的情形，却把新条件与返回值对齐到同一级。空列表分支仍无法执行。|
|[`powerset`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=powerset)|5|0|失败 · 2|失败 · 2|失败 · 3|仍失败 → 仍失败 → 仍失败|只给带首元素的子集补上空集，仍漏掉所有不含首元素的非空子集。|
|[`quicksort`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=quicksort)|13|0|通过 · 1|通过 · 1|失败 · 3|导入 → 无变化 → 导入|两次随机选枢轴被导入白名单拦截，一次没有实际修改。与枢轴相等的重复元素仍会丢失。|
|[`rpn_eval`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=rpn_eval)|6|0|失败 · 3|失败 · 3|失败 · 3|回归 → 回归 → 回归|本意是交换操作数顺序，实际多插入一次出栈。二元运算在取值前已多消耗一个元素。|
|[`shunting_yard`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=shunting_yard)|6|0|失败 · 3|失败 · 3|通过 · 2|语法 → 仍失败 → 仍失败|尝试修改弹栈条件，仍没有将读到的运算符放入栈中，输出继续缺运算符。|
|[`wrap`](https://eason20050822.github.io/repopilot-coding-agent/#/eval?study=quixbugs&program=wrap)|5|0|失败 · 3|失败 · 3|验收失败 · 1|语法 → 语法 → 语法|修改了切分边界，但分段缩进使条件缺少子句。循环结束时最后一段文本仍未加入输出。|

## 三个容易读错的结果

### 找到正确函数仍然选错修改位置

在 `find_first_in_sorted` 中，右端初值是数组长度。v2 第二轮收紧循环边界，通过原测试与新增的枚举检查。v3 三轮都生成了相同摘要的正确补丁，去重前分别排在第 9、10、10 位。第 5 行循环和第 11 行分支都被 3 个失败用例与 4 个成功用例经过。首轮分支修改得 29 分，循环修改只得 16 分。分支发生回归后，同函数同类操作的分数也下降。三轮最终先后尝试分支、布尔连接和偏移修改，全部失败。这里有明确的排序损失。

### 原测试不足以排除不收敛

早期三组去重后共有 13 份成功补丁，12 份通过新增性质检查。每组检查都在模型和规则执行结束后才编写，先在原项目上验证会失败，再检查成功补丁。覆盖重复值、短序列枚举、空输入、表达式优先级、嵌套结构和空格保留等行为。模型对 `wrap` 的补丁补上了最后一段文本，原有 5 项测试全部通过。但在窄列宽且剩余字符串以空格开头时，切分点可以为零。下一轮仍收到同一串输入，附加检查触发了生产代码行事件上限。原测试成绩照录，追加验收失败。

### 运行预算也会排除正确但昂贵的实现

在 `levenshtein` 上，一份经审阅的递归修改只有一项因行事件上限失败。另取副本，取消行事件保护但保留 30 秒墙钟超时，原始实现仍失败 5 项，同一补丁通过 6 项、跳过 1 项。该检查只说明对资源限制的敏感性，没有补计为第 11 题。

## 核查与复现

[66 次运行与摘要](../backend/benchmark/experiments/transfer.json) · [新增检查](../backend/benchmark/transfer_checks.py) · [检查结果](../backend/benchmark/experiments/transfer_acceptance.json) · [候选排名和资源限制复查](../backend/benchmark/experiments/transfer_probes.json)

[v4 预注册](V4_HARNESS_PROTOCOL.md) · [额外十组性质](../backend/benchmark/v4_properties.py) · [v4 原始回执与上游 MIT 许可](../backend/benchmark/experiments/v4_harness.json)。v4 在推理前固定全部 22 组检查，全部推理结束后只对原测试优胜补丁追加验收。运行 `python -m backend.benchmark.v3_report --check` 可离线核对该表与归档。

早期三组按[协议](TRANSFER_PROTOCOL.md)获取固定上游源码，在 CPython 3.12 下运行 `python -m backend.benchmark.transfer --source .local/QuixBugs --check` 复核两组本地规则。早期三组公开记录只存上游身份、测试结果、候选元数据和内容摘要，未发布第三方项目副本与外部模型的完整原始会话。模型生成未承诺逐字确定性，公开摘要可核对归档，无法由摘要还原补丁。独立模型复跑应单列结果。只有保留了相同摘要且已审阅的本机原始记录，才能用 `python -m backend.benchmark.transfer_acceptance --source .local/QuixBugs --records .local/transfer --check` 直接核验全部成功补丁。用于采集排名与检查预算的[脚本](../backend/benchmark/transfer_probes.py)对取消行事件保护的补丁额外要求提供已审阅的 SHA-256。主报告与看板生成不执行外部代码。
