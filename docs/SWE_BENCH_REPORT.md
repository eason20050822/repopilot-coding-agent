# RepoPilot 微型 SWE-bench 评测

在 40 个独立的 Python 微型工程中，每种策略都从全新副本开始，使用真实 pytest 验收。这是自建的定向回归集，未使用官方 SWE-bench 数据，分数不能外推到开源仓库。

生成时间 2026-12-27T08:07:34.087332+00:00。运行环境 Python 3.11.9 · pytest 9.2.0 · LangGraph 1.0.10 · OS Windows。

题库内容 SHA-256 `a561320a743340b0632cf3f944f8f0a99b65f9cf170bcdf4f2a54d771fd33015`。

## 三种策略的结果

|版本|策略|首轮通过|三轮内通过|曾引入回归|平均尝试|补丁语法合法|上下文节省|
|---|---|---:|---:|---:|---:|---:|---:|
|v1|Baseline-SingleFile|1/40 (2.50%)|1/40 (2.50%)|75.00%|0.93|100.00%|48.52%|
|v1|SingleShot-AST|3/40 (7.50%)|3/40 (7.50%)|85.00%|1.00|100.00%|26.93%|
|v1|RepoPilot-Full|3/40 (7.50%)|11/40 (27.50%)|92.50%|2.65|100.00%|26.67%|
|v2|Baseline-SingleFile|4/40 (10.00%)|4/40 (10.00%)|57.50%|0.85|100.00%|48.52%|
|v2|SingleShot-AST|17/40 (42.50%)|17/40 (42.50%)|35.00%|0.95|100.00%|32.27%|
|v2|RepoPilot-Full|18/40 (45.00%)|26/40 (65.00%)|45.00%|1.68|100.00%|33.18%|

## 开发题与新增题分开看

首批 001–025 用于检查错误和调整规则。提交 [760782a](https://github.com/eason20050822/repopilot-coding-agent/commit/760782a84b1dee79ebf2fec84b6ed37732cc1a76) 固定了 v2 算法。之后新增的题目由未读取求解器的独立智能体编写。两组均为自建题，样本量有限。

|题组|版本|完整组首轮通过|三轮内通过|引发回归的题数|实际回滚次数|
|---|---|---:|---:|---:|---:|
|开发题|v1|3/25|11/25 (44.00%)|22|53|
|开发题|v2|17/25|25/25 (100.00%)|7|8|
|新增题|v1|0/15|0/15 (0.00%)|15|42|
|新增题|v2|1/15|1/15 (6.67%)|11|33|

逐题配对后，完整组 Pass@3 变化 +37.50 个百分点。两版均通过 11 题，仅 v2 通过 15 题，仅 v1 通过 0 题，两版均未通过 14 题。

v2 新通过的编号为 003、004、005、007、008、009、010、012、013、014、015、018、020、023、033。v2 仍未通过的编号为 026、027、028、029、030、031、032、034、035、036、037、038、039、040。

## 逐项替换组件的对照实验

使用同一份代码和三轮预算，每次只改变表中列出的机制。为便于在节点边界调整输入，实验使用 Python 驱动。第一行重新执行全部用例，并逐题校验与 LangGraph 的候选、测试 ID 和回滚结果一致。

|实验条件|首轮通过|三轮内通过|曾回归|平均尝试|较完整组少通过|
|---|---:|---:|---:|---:|---:|
|完整 v2|18|26|18|1.68|0|
|替换为 v1 候选与评分|4|11|35|2.42|15|
|替换为 v1 索引与排序|18|24|19|1.62|2|
|移除调用边|18|25|18|1.70|1|
|去掉失败线索|17|26|18|1.70|0|
|重试不扩展检索|18|24|18|1.62|2|

移除调用边仍保留符号 BM25 检索。去掉失败线索仍会排除已经试过的补丁。不扩展检索时保留错误提示，但不优先未看过的函数。各项可能相互作用，差值不可相加。逐题记录见 [controls.json](../backend/benchmark/controls.json)。运行 `python -m backend.benchmark.controls --check` 可复验。

## 定位与补丁生成分别卡在哪里

依据原始问题、代码和验收契约，每题由独立编写者选定一处主要故障函数。标注时不读取求解器、补丁或结果。下表统计完整流程的实际检索事件，每次最多三个片段。首次检索排名与所有轮次累计命中均按题计数。“曾生成候选”表示至少一轮提案的目标与参考函数相同，包含回滚的提案。

|版本|题组|题数|首位命中|首轮前三命中|任一轮命中|曾生成候选|修复通过|
|---|---|---:|---:|---:|---:|---:|---:|
|v1|开发|25|4|24|24|18|11|
|v1|新增|15|3|13|14|6|0|
|v1|全部|40|7|37|38|24|11|
|v2|开发|25|6|23|25|25|25|
|v2|新增|15|3|12|15|8|1|
|v2|全部|40|9|35|40|33|26|

参考函数只是一种合理的修复位置。例如 029 既涉及值班表更新，也涉及调度台持有的旧视图。检索到参考函数不能证明找到了具体错误行，其他位置也可能有可行修复。“修复通过”按整个题组计数，不要求修改参考函数。[逐题标注](../backend/benchmark/locations/)与[各轮候选排名](../frontend/public/data/localization.json)可独立检查。

## 怎样读指标

- Pass@1 和 Pass@3 是固定策略在第 1 次和最多 3 次内通过整套测试的题目比例。这里没有随机采样。两种单轮策略只提交一次，所以两列相同。
- 三组都运行基线以核算回归。单文件组仅按文件名与源码词项选一个文件。SingleShot-AST 使用符号检索。完整组允许根据失败输出重新检索并更换补丁。本地补丁合成器只读取生产代码片段、问题描述和允许的反馈。
- v1 在排序之后排除测试文件，测试符号仍会间接影响词频。v2 在排序前排除测试符号。完整 v2 还从复现日志提取失败测试名、异常类型和生产代码栈帧。两版都不把验收文件作为补丁目标。034 的异步测试在初次超时后补了等待上限，断言与生产代码保持原样。两版使用相同的限时测试重新测量。
- 回归破坏率按题统计，只要任意一轮丢失原先通过的测试就计入，包含回滚前的错误。每题平均尝试数包含没有候选的 0 轮题。语法合法率的分母是生成的补丁数，分子是通过精确应用且所有修改文件均可编译的补丁数。
- 上下文节省按每题最后一轮选中片段和紧凑符号表占完整生产代码的比例求均值。按最长 8 个字符的字母数字串、标点与中文单字估算，不计测试、问题描述、反馈或多轮累计消耗。这项代理指标不代表厂商 API 计费。负值表示小项目中额外元数据反而增加上下文。

## 可复现实验

```powershell
python -m backend.benchmark.run_swe_eval
```

逐轮数据在 [results.json](../backend/benchmark/results.json)。下表中数字表示首次通过的轮次，× 表示未通过。

|题号|类别|问题|v1 单文件|v1 AST|v1 完整|v2 单文件|v2 AST|v2 完整|
|---|---|---|---:|---:|---:|---:|---:|---:|
|001|boundary|满载货物误选更贵的运单|×|1|1|×|×|1|
|002|boundary|数据回填漏掉尾页|×|×|3|×|1|1|
|003|boundary|工资核算漏计周期末工作日|×|×|×|×|1|1|
|004|boundary|负时间偏移落入触发后的采样桶|×|×|×|×|1|1|
|005|boundary|会议室交接时重复计算并发数|×|×|×|×|×|2|
|006|state|配额同步后零额度未生效|1|1|1|1|1|1|
|007|state|团体登机后乘客分类不符|×|×|×|×|1|1|
|008|state|重置队列后老监控面板停更|×|×|×|1|1|1|
|009|state|编辑草稿改写历史发布记录|×|×|×|×|1|1|
|010|state|订阅者变更导致订单通知漏发|×|×|×|×|×|2|
|011|async|报价到期瞬间仍命中旧值|×|1|1|×|1|1|
|012|async|切换语言后复用旧目录|×|×|×|×|1|1|
|013|async|别名改写后读到旧昵称|×|×|×|1|1|1|
|014|async|并发写入丢失库存增量|×|×|×|×|1|1|
|015|async|批量预览与原始链接错位|×|×|×|×|1|1|
|016|parsing|货架扫码错误接收附加字符|×|×|3|×|1|1|
|017|parsing|播客清单丢失带冒号的字段|×|×|3|×|×|2|
|018|parsing|布尔值误作重试次数|×|×|×|1|1|1|
|019|parsing|多语标签检索遗漏大小写变体|×|×|3|×|1|1|
|020|parsing|发票导入时半分临界值舍入错误|×|×|×|×|1|1|
|021|regression|站台换班时仍显示上一班车|×|×|3|×|×|2|
|022|regression|静音覆盖被混音预设吞掉|×|×|2|×|×|2|
|023|regression|私有镜像端口污染版本标签|×|×|×|×|×|2|
|024|regression|备选风格过滤过严|×|×|3|×|×|2|
|025|regression|审阅摘录丢失末行|×|×|2|×|×|2|
|026|boundary|同日归还和取件导致可租数量偏低|×|×|×|×|×|×|
|027|boundary|分块接收电表读数时中文表名偶发解码失败|×|×|×|×|×|×|
|028|boundary|换乘次数受限时漏报可行低价路线|×|×|×|×|×|×|
|029|state|换班后调度台仍显示上一班人员|×|×|×|×|×|×|
|030|state|照片重新打标后旧标签仍命中|×|×|×|×|×|×|
|031|state|座位预订被拒后余票与订单不符|×|×|×|×|×|×|
|032|async|异步通知中途变更订阅导致漏发或多发|×|×|×|×|×|×|
|033|async|并发查询运费时承运商与报价错配|×|×|×|×|1|1|
|034|async|旧的上传限额查询在失效后干扰新策略|×|×|×|×|×|×|
|035|parsing|私有镜像仓库的端口被误认成标签|×|×|×|×|×|×|
|036|parsing|订阅关键词中的标点导致工单误报和漏报|×|×|×|×|×|×|
|037|parsing|分页链接中的标点使同步任务中断|×|×|×|×|×|×|
|038|regression|派送线路无法关闭默认选项|×|×|×|×|×|×|
|039|regression|多装卸口停用报告重复计算重叠时段|×|×|×|×|×|×|
|040|regression|工单通知仍发送给已取消的订阅|×|×|×|×|×|×|

## 为什么不同 Python 版本会改变回归率

公开看板的正式基准使用 Python 3.11。主实验在 Python 3.10、3.12 和 3.13 均可复现同一组结构化结果。在 Python 3.14.11 重新执行 240 组主实验时，所有补丁、轮次、最终状态和通过率保持一致，但 9 组首轮的失败项和回归项不同。完整记录分别保存在 [3.14 主实验](../backend/benchmark/references/3.14/results.json)和 [3.14 消融实验](../backend/benchmark/references/3.14/controls.json)。

019 的 v1 和 029 的两个版本都曾把返回类型里的 `|` 误改成 `&`。三种策略都选过这一候选。编译能通过，Python 3.11 在定义函数时却会抛出 TypeError，导致整个模块收集失败，三项原先通过的测试消失。3.14 推迟注解求值，只调用函数时仍可运行测试。候选没有修好原问题，两边最终都撤回了改动。

|曾引入回归的题数|单文件|单轮 AST|完整流程|
|---|---:|---:|---:|
|v1 · Python 3.11|30|34|37|
|v1 · Python 3.14|28|32|36|
|v2 · Python 3.11|23|14|18|
|v2 · Python 3.14|22|13|18|

完整组按题统计，首轮少一次回归并不一定减少总数。比如 029 的 v2 还有后续回归。复核时 `--check` 打印当前解释器使用的参考文件，保留对所有失败标识的严格校验。若要比较自己生成的两套数据，在两次评测中分别使用不同的 `--output` 目录。

## 成功补丁能否通过额外用例

主实验归档后，将六种版本与策略组合中通过验收的补丁按题号和内容去重，得到 26 份。另由三组编写者根据原始项目、问题说明和接口契约设计[补充测试](../backend/benchmark/acceptance/)，编写时不读取求解器、补丁和结果。用例在提交 [a78b91a](https://github.com/eason20050822/repopilot-coding-agent/commit/a78b91a) 固定后才与已通过的补丁合并验证。

重新运行 `python -m backend.benchmark.verify_patches --check` 会在每个临时副本中加入新文件，先运行原始工程，再应用归档补丁。两次必须执行相同的测试集合。共 31 条新增用例，修复前 30 条失败，修复后全部通过。26 份补丁也保留了原验收结果。例如 021 新增跨年零点换班且下班车取消的场景，033 新增中间承运商拒单、其余报价逆序到达的场景。[逐项记录](../backend/benchmark/acceptance.json)保存了用例名、失败清单与内容摘要。

这项事后检查只覆盖已经成功的 26 题，检验的是已有补丁能否经受更多输入。它不会改变原来的三轮通过率，也无法估计求解器面对陌生任务的表现。

## 五个 Bad Case 复盘

完整流程在自建的 25 道开发题上从 11 题提升到 25 题，新增的 15 题只从 0 题提升到 1 题。唯一修好的新增题是 033。下面选两对业务规则接近、实现不同的案例，再看一个异步缓存故障，解释为什么不能把开发题的通过率当作泛化能力。每轮回归数均与原始基线比较，同一个测试多次变红只代表多次误改。

### 005 · 会议室交接，排序的第二个字段决定峰值

[`test_reuse_between_adjacent_slots`](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/005_room_overlap/test_rooms.py#L6-L18) 中，前一场第 60 分钟结束，后一场同一分钟开始。只需 1 间会议室，程序却报 2 间。基线 4 项通过、3 项失败。

[v1 的三次尝试](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=005&version=v1) 分别放宽零时长校验、将整段追加改成逐项展开、将峰值改成最小值，新增回归依次为 1、3、2 项。第二轮把时间段拆成了两个整数，下游解包时报错。这个新错误来自补丁，回滚后继续追它会偏离最初的房间数问题。

[v2 第一轮](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=005&version=v2) 把结束时刻算成开始时刻减时长，新增 2 项回归。回滚后，检索结果首次包含 [`occupancy_events`](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/005_room_overlap/occupancy.py#L4-L11)。第二轮的 `tie-order` 修改了次排序键，让同刻的释放事件（−1）先于占用事件（+1），7 项全部通过。下一步可以对输入顺序做排列测试，检查同一批会议的峰值是否稳定。

### 026 · 租赁交接，同一业务规则换了写法就失效

[`test_same_day_handover_in_either_import_order`](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/026_gear_rental/test_rental_calendar.py#L30-L35) 已经做了这个排列测试。库存 10 台，相邻两单分别占 6 台、4 台，无论先录哪一单，都应剩 4 台。[原实现](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/026_gear_rental/rental_ledger.py#L20-L34) 只按日期稳定排序。后单先录时，同日取走 4 台排在归还 6 台之前，瞬时占用被算成 10 台。

基线 4 项通过、2 项失败。[v2 的三轮补丁](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=026&version=v2) 都改在正确函数 `peak_usage` 里，却分别放宽非空区间判断、颠倒起点和终点的截取函数。三轮都额外破坏了 `test_bookings_touching_only_the_query_endpoints`，三次都回滚。005 的规则能翻转 `sorted` 中现成的次排序键，这里用的是原地 `sort`，还缺少次排序键。下一步应检验“同日变动合并后再统计峰值”的候选，保留查询端点用例作为约束。

### 023 · 镜像标签，两个相同的分隔符承担不同职责

[`test_explicit_port_is_part_of_repository`](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/023_release_label/test_releases.py#L6-L10) 是基线唯一的失败项，另有 6 项通过。输入 `infra:registry.local:5000/tools/builder:v3` 中，团队是 `infra`，端口属于仓库名，标签只有 `v3`。

[v1](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=023&version=v1) 先后误改列表追加、去重判断和团队字段的切分方向，每轮都新增 3 项回归。[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=023&version=v2) 第一轮直接命中 [`parse_release`](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/023_release_label/image_reference.py#L13-L18)，却也先改了第一处切分，连 `test_ordinary_tagged_image` 都失败。回滚后第二轮保留团队字段的左切，只把剩余引用改为从右切一次，7 项全过。函数命中率掩盖了同一函数内选错表达式的问题，可以再记录首次正确修改所在行。

### 035 · 标签可省略时，右切一次也无法处理所有输入

新增工程的 [三条失败用例](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/035_image_reference/test_deploy_queue.py#L30-L45) 分别包含端口加显式标签、只有端口、端口加摘要。另有 4 项基线通过。`localhost:8081/web` 应追加默认标签，已用摘要固定的引用则应保持原样。

[`parse_image_ref`](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/035_image_reference/image_reference.py#L23-L33) 在第一个冒号切分。[v2 第一轮](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=035&version=v2) 改了仓库名的空白校验，没有新增回归，原来 3 项仍失败。第二、三轮分别改了默认标签条件和摘要校验，新增 2、3 项回归，均破坏了 `test_digest_pin_does_not_gain_a_default_tag`。三轮都没有改变端口识别。改进时应先隔离摘要，再比较最后一个冒号和最后一个斜杠的位置，同时保留空标签拒绝测试。这个输入契约比 023 多了“标签缺省”这一种状态。

### 034 · 异步缓存，旧任务完成时还拥有写入权吗

[`test_old_success_arriving_last_cannot_undo_a_policy_change`](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/034_policy_cache/test_upload_guard.py#L88-L130) 让新查询先返回限额 50，再让旧查询返回 100。原请求可以收到旧结果，但后续大小为 70 的上传仍应被拒绝。基线 3 项通过、3 项失败。[`PolicyCache._refresh`](https://github.com/eason20050822/repopilot-coding-agent/blob/79d27baef8b384e85025c64230989fda55aeea1c/backend/benchmark/repos/034_policy_cache/policy_cache.py#L11-L28) 无条件写回，且在退出时按键清理进行中的任务。旧请求成功会覆盖新策略，旧请求失败也可能移除新任务的登记。

初次评测时，[v1 第三轮](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v1) 给自定义 `get` 多传了一个参数。调用在发出启动信号前就抛出 `TypeError`，等待信号的测试挂起，触发进程超时。本次报告采用[为信号和场景分别设置 1 秒、2 秒上限](https://github.com/eason20050822/repopilot-coding-agent/commit/79d27baef8b384e85025c64230989fda55aeea1c)后两版重跑的结果。正式记录中该轮 2 项报 `TypeError`，4 项报测试级 `TimeoutError`，共新增 3 项回归。进程正常返回测试失败，沙箱的 `timed_out` 为假。

[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v2) 第一轮把限额相等也判为超限，破坏了 `test_reuses_team_limits_and_invalidates_only_the_named_team`。第二轮改了零字节校验，没有新增回归，仍有 3 项失败。两轮均回滚，第三次定位后无新候选。下一步应围绕任务身份或代次同时约束写回与清理，并分别验证旧任务迟到成功和迟到失败两种顺序。
