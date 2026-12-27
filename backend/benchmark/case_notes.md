## 为什么不同 Python 版本会改变回归率

公开看板的正式基准使用 Python 3.11。主实验在 Python 3.10、3.12 和 3.13 均可复现同一组结构化结果。在 Python 3.14.11 重新执行 240 组主实验时，所有补丁、轮次、最终状态和通过率保持一致，但 9 组首轮的失败项和回归项不同。完整记录分别保存在 [3.14 主实验](./references/3.14/results.json)和 [3.14 消融实验](./references/3.14/controls.json)。

019 的 v1 和 029 的两个版本都曾把返回类型里的 `|` 误改成 `&`。三种策略都选过这一候选。编译能通过，Python 3.11 在定义函数时却会抛出 TypeError，导致整个模块收集失败，三项原先通过的测试消失。3.14 推迟注解求值，只调用函数时仍可运行测试。候选没有修好原问题，两边最终都撤回了改动。

|曾引入回归的题数|单文件|单轮 AST|完整流程|
|---|---:|---:|---:|
|v1 · Python 3.11|30|34|37|
|v1 · Python 3.14|28|32|36|
|v2 · Python 3.11|23|14|18|
|v2 · Python 3.14|22|13|18|

完整组按题统计，首轮少一次回归并不一定减少总数。比如 029 的 v2 还有后续回归。复核时 `--check` 打印当前解释器使用的参考文件，保留对所有失败标识的严格校验。若要比较自己生成的两套数据，在两次评测中分别使用不同的 `--output` 目录。

## 成功补丁能否通过额外用例

主实验归档后，将六种版本与策略组合中通过验收的补丁按题号和内容去重，得到 26 份。另由三组编写者根据原始项目、问题说明和接口契约设计[补充测试](./acceptance/)，编写时不读取求解器、补丁和结果。用例在提交 [a78b91a](https://github.com/eason20050822/repopilot-coding-agent/commit/a78b91a) 固定后才与已通过的补丁合并验证。

重新运行 `python -m backend.benchmark.verify_patches --check` 会在每个临时副本中加入新文件，先运行原始工程，再应用归档补丁。两次必须执行相同的测试集合。共 31 条新增用例，修复前 30 条失败，修复后全部通过。26 份补丁也保留了原验收结果。例如 021 新增跨年零点换班且下班车取消的场景，033 新增中间承运商拒单、其余报价逆序到达的场景。[逐项记录](./acceptance.json)保存了用例名、失败清单与内容摘要。

这项事后检查只覆盖已经成功的 26 题，检验的是已有补丁能否经受更多输入。它不会改变原来的三轮通过率，也无法估计求解器面对陌生任务的表现。

## 中文报障中加上入口名，会更容易修好吗

同一批 40 个项目、同样的三轮预算。三位独立编写者只根据原始报障转述中文，去掉代码标识符，保留业务条件和必要的输入样例。每题再复制一份，只在开头加上英文原题里已出现的函数、方法或类名。两套输入和提取规则在 [0406508](https://github.com/eason20050822/repopilot-coding-agent/commit/0406508) 固定后，两个版本各跑 80 次 LangGraph 和真实 pytest。

|完整流程|中文报障|首轮通过|三轮内通过|曾引入回归|
|---|---|---:|---:|---:|
|v1|只描述现象|3/40|10/40|35/40|
|v1|另附入口名|1/40|9/40|39/40|
|v2|只描述现象|13/40|22/40|19/40|
|v2|另附入口名|13/40|22/40|21/40|

**v2 的总数相同，解决的题目却换了四道。** 两种中文输入都在开发题上通过 21/25，在新增题上只通过 033。以下差异均来自实际候选。

|题号|只描述现象|另附入口名|
|---|---|---|
|007|第一轮改了剩余座位计算，后两轮调整了判断条件，均失败。|首轮进入 `board_party`，第二轮调回成人与儿童的参数顺序，成功。|
|009|未提出补丁。|首轮就在 `ReleaseArchive.publish` 将浅拷贝改成深拷贝，成功。|
|003|第三轮在 `dates_in_period` 补上少算的最后一天，成功。|前两轮相同，第三轮转向 `payable_days` 的日期校验，失败。|
|011|第二轮在 `StoredQuote.valid_at` 修正到期时刻的比较符，成功。|附上 `QuoteService.quote` 后没有提出补丁。|

入口名可以帮助检索，也可能让有限的候选预算花在外层函数。英文原题的 26/40 与中文转述的 22/40 还涉及措辞差异，无法单独归因于语言。这个对照复用了同一批测试和项目，不增加样本量，也不改变主榜。运行 `python -m backend.benchmark.issue_variants --check` 复验。[中文输入](./issues_zh/) · [逐轮记录](./issue_variants.json) · [Python 3.14 记录](./references/3.14/issue_variants.json)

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
