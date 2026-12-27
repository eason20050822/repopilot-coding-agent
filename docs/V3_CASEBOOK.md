# 逐题复盘 · 旧新增 15 题与冻结后 30 题

[返回总报告](V3_REPORT.md) · [打开交互看板](https://eason20050822.github.io/repopilot-coding-agent/#/eval)

每条列出完整流程的实际提案、回滚与补充验收。诊断文字依据实际代码、补丁与测试复核后撰写，不传入求解器。参考函数是出题者标注的一个合理位置，其他修复点也可能成立。

## 旧新增

### 026 · 同日归还和取件导致可租数量偏低

**关键约束**　同一时刻先归还再借出，结果与导入顺序无关。

参考位置 `rental_ledger.py:peak_usage`。同日取件和归还按导入顺序逐笔更新峰值，可能重复计算当天已可再租的相机。

[原始工程](../backend/benchmark/repos/026_gear_rental/) · [独立验收](../backend/benchmark/acceptance/test_026.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=026)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=026&version=v2)|2|`rental_ledger.py:peak_usage` · `boundary` 回滚（回归 1）<br>`rental_ledger.py:peak_usage` · `builtin` 回滚（回归 1）<br>`rental_ledger.py:peak_usage` · `builtin` 回滚（回归 1）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=026&version=v3)|1|`rental_ledger.py:peak_usage` · `signed-ties` 通过|1/1|

**v2**　改了区间是否相交，又交换两次裁剪用的最小值和最大值。三个补丁都让原有通过项失败，仍没处理同刻事件顺序。

**v3**　识别同一列表写入的正负变化量，把它作为相同时间的第二排序键。

**补充检查覆盖的行为**　穷举五条记录的 120 种排列和 28 个查询窗口，逐日核算峰值。

**事后候选检查 · v2**　共 6 份不同补丁，原流程试过 3 份，另外检查 3 份。0 份通过原测试，0 份同时通过补充验收。

### 027 · 分块接收电表读数时中文表名偶发解码失败

**关键约束**　分块边界可能落在多字节字符内部，完整行应立即产出。

参考位置 `meter_lines.py:iter_lines`。逐块独立解码会把跨块的合法多字节字符误判为损坏，导致电表读数解析中断。

[原始工程](../backend/benchmark/repos/027_meter_stream/) · [独立验收](../backend/benchmark/acceptance/test_027.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=027)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=027&version=v2)|1|`meter_lines.py:iter_lines` · `method` 回滚<br>`meter_lines.py:iter_lines` · `split-once` 回滚（回归 2）<br>`meter_lines.py:iter_lines` · `presence` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=027&version=v3)|1|`meter_lines.py:iter_lines` · `incremental-codec` 通过|2/2|

**v2**　已找到发生解码异常的函数，却只改了换行切分方向、次数和末行判断。异常发生在这些逻辑之前。

**v3**　从逐块转换推导增量编解码器，将循环输入和解码表达式一起修改，保留严格错误处理。

**补充检查覆盖的行为**　遍历两处切分位置的所有组合，覆盖四字节字符、空块、回车换行及末尾截断。

**事后候选检查 · v2**　共 7 份不同补丁，原流程试过 3 份，另外检查 4 份。0 份通过原测试，0 份同时通过补充验收。

### 028 · 换乘次数受限时漏报可行低价路线

**关键约束**　到达同一站的最低价格还取决于剩余可用次数。

参考位置 `transit_fares.py:cheapest_fare`。每站只保留最低票价，忽略已乘车次数，可能丢弃换乘上限内能到达终点的最优路线。

[原始工程](../backend/benchmark/repos/028_transfer_planner/) · [独立验收](../backend/benchmark/acceptance/test_028.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=028)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=028&version=v2)|2|`transit_fares.py:cheapest_fare` · `boundary` 回滚<br>`transit_fares.py:cheapest_fare` · `boundary` 回滚（回归 2）<br>`transit_planner.py:TransitPlanner.quote` · `boundary` 回滚（回归 2）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=028&version=v3)|1|`transit_fares.py:cheapest_fare` · `state-dimension` 通过|1/1|

**v2**　在费用和次数比较中切换等号，仍用站点作为唯一键。便宜但没有余量的路径继续挤掉可行路径。

**v3**　匹配初始、出队与入队记录，把受上限约束的维度同步补到字典的初始键、查询和写入位置。

**补充检查覆盖的行为**　在含环及零票价边的 18 张图上，用按步数松弛的独立算法核验 1,800 次询价。

**事后候选检查 · v2**　共 14 份不同补丁，原流程试过 3 份，另外检查 11 份。0 份通过原测试，0 份同时通过补充验收。其中 2 份导致测试收集失败。

### 029 · 换班后调度台仍显示上一班人员

**关键约束**　已经发出的只读视图必须继续看到新内容，接班失败不能改变现状。

参考位置 `crew_roster.py:ShiftRoster.replace_shift`。换班时替换了值班表的底层字典，已打开的调度台仍通过原视图查询上一班人员。

[原始工程](../backend/benchmark/repos/029_shift_board/) · [独立验收](../backend/benchmark/acceptance/test_029.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=029)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=029&version=v2)|2|`shift_dispatch.py:DispatchBoard.lookup` · `arithmetic` 回滚（回归 3）<br>`crew_roster.py:ShiftRoster.check_in` · `boolean` 回滚（回归 1）<br>`crew_roster.py:ShiftRoster.check_in` · `predicate` 回滚（回归 2）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=029&version=v3)|1|`crew_roster.py:ShiftRoster.replace_shift` · `preserve-identity` 通过|1/1|

**v2**　首轮就检索到了替换函数，但把返回类型的联合符号当作运行时运算符，随后改了登记校验。

**v3**　排除类型注解。沿成员返回关系识别外部持有的容器，先构造替代内容，再原地更新。

**补充检查覆盖的行为**　检查两块先后接入的看板、半途中断的输入、下一次换班和新增人员。

**事后候选检查 · v2**　共 4 份不同补丁，原流程试过 3 份，另外检查 1 份。0 份通过原测试，0 份同时通过补充验收。其中 1 份导致测试收集失败。

### 030 · 照片重新打标后旧标签仍命中

**关键约束**　主记录替换时，反向索引和计数必须一起移除旧关系。

参考位置 `photo_gallery.py:Gallery.publish`。重新发布照片时只向索引添加新标签，已移除的标签仍能命中该照片并计入侧栏。

[原始工程](../backend/benchmark/repos/030_gallery_index/) · [独立验收](../backend/benchmark/acceptance/test_030.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=030)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=030&version=v2)|2|无候选|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=030&version=v3)|1|`photo_gallery.py:Gallery.publish` · `reuse-inverse` 通过|1/1|

**v2**　检索到发布函数后没有产生可用补丁。单个运算符替换无法表达先清理旧关系再写入的操作。

**v3**　查找同类方法中取出旧值、同步清理另一张表的逻辑。在覆盖既有键前调用已存在的逆操作。

**补充检查覆盖的行为**　固定种子模拟 120 次发布和撤回，每一步都与根据最新记录重建的索引比较。

**事后候选检查 · v2**　共 0 份不同补丁，原流程试过 0 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。

### 031 · 座位预订被拒后余票与订单不符

**关键约束**　批量修改要全部成功或撤销已完成的动作，还要允许复用原有资源。

参考位置 `group_holds.py:HoldDesk.reserve`。整笔预订获准前就释放原座位并逐区扣票，后续分区拒绝请求时余票与原订单不符。

[原始工程](../backend/benchmark/repos/031_event_holds/) · [独立验收](../backend/benchmark/acceptance/test_031.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=031)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=031&version=v2)|1|`group_holds.py:group_lines` · `boundary` 回滚（回归 1）<br>`venue_inventory.py:SeatInventory.take` · `boundary` 回滚（回归 1）<br>`venue_inventory.py:SeatInventory.release` · `boolean` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=031&version=v3)|2|`group_holds.py:HoldDesk.reserve` · `compensating-batch` 通过|1/1|

**v2**　首轮首位就是正确入口，但修改的是数量校验、容量比较和退回约束。改这些条件无法撤销先前的写入。

**v3**　通过构造器注入的成员类型追踪到两个方法，识别同字段成对增减。只为已成功的动作登记逆操作，按后进先出补偿。

**补充检查覆盖的行为**　让余额不足和未知分区轮流在最后一步失败，检查原持有量，随后成功改订并全部撤销。

**事后候选检查 · v2**　共 9 份不同补丁，原流程试过 3 份，另外检查 6 份。0 份通过原测试，0 份同时通过补充验收。

### 032 · 异步通知中途变更订阅导致漏发或多发

**关键约束**　一轮投递以开始时的订阅名单为准，变更留到下一轮生效。

参考位置 `notice_bus.py:NoticeBus.send`。发送期间直接遍历可变订阅列表，中途增删订阅会改变本应在发送开始时确定的收件人。

[原始工程](../backend/benchmark/repos/032_notice_bus/) · [独立验收](../backend/benchmark/acceptance/test_032.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=032)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=032&version=v2)|3|无候选|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=032&version=v3)|2|`notice_bus.py:NoticeBus.send` · `snapshot-iteration` 通过|1/1|

**v2**　进入候选集的函数确实在做投递，但旧规则只识别简单字段和单变量循环，解包遍历查表结果时没有补丁。

**v3**　识别被调用的循环绑定变量，对可能变动的迭代源先做快照，保持原注册顺序。

**补充检查覆盖的行为**　嵌套报告各自获得独立快照，重复订阅不被合并。

**事后候选检查 · v2**　共 0 份不同补丁，原流程试过 0 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。

### 033 · 并发查询运费时承运商与报价错配

**关键约束**　并发启动与结果配对是两件事，每份报价必须对应提交时的承运方。

参考位置 `carrier_pool.py:query_carriers`。将按完成顺序返回的报价与按配置顺序排列的承运商配对，导致价格错配或误删可用选项。

[原始工程](../backend/benchmark/repos/033_shipping_quotes/) · [独立验收](../backend/benchmark/acceptance/test_033.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=033)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=033&version=v2)|2|`carrier_pool.py:query_carriers` · `submission-order` 通过|1/1|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=033&version=v3)|1|`carrier_pool.py:query_carriers` · `submission-order` 通过|1/1|

**v2**　旧版已有按提交顺序读取并发任务的规则，第一条候选就通过。它是新增 15 题中唯一的成功题。

**v3**　保留该能力。已创建的任务仍并发运行，按提交顺序等待，不把完成顺序与名称压在一起。

**补充检查覆盖的行为**　中间服务先拒单，免费和付费结果错序返回，核对顺序、费用和缺席项。

**事后候选检查 · v2**　共 2 份不同补丁，原流程试过 1 份，另外检查 1 份。1 份通过原测试，1 份同时通过补充验收。 `submission-order`（三轮内试过）的补充检查有 0/1 项失败。

### 034 · 旧的上传限额查询在失效后干扰新策略

**关键约束**　失效后已经在途的旧任务可以结束，但不能回填新值或清除后继任务。

参考位置 `policy_cache.py:PolicyCache._refresh`。已失效的查询结束时仍能写回旧限额或移除新查询记录，导致后续检查读到旧值或重复请求。

[原始工程](../backend/benchmark/repos/034_policy_cache/) · [独立验收](../backend/benchmark/acceptance/test_034.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=034)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v2)|未命中|`upload_guard.py:UploadGuard.allows` · `boundary` 回滚（回归 1）<br>`upload_guard.py:UploadGuard.allows` · `boundary` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=034&version=v3)|未命中|`upload_guard.py:UploadGuard.allows` · `boundary` 回滚（回归 1）<br>`policy_cache.py:PolicyCache._refresh` · `task-ownership` 通过|1/1|

**v2**　第二轮才检索到异步刷新函数。两次实际提案都在改上传大小门槛，没有保护跨越等待点的两个写入位置。

**v3**　将任务登记和刷新方法关联起来。缓存回写以及清理前都比对任务身份，旧任务不能再操作新槽位。

**补充检查覆盖的行为**　控制三代任务交错完成，取消一个等待者，并让前两代分别抛错和迟到返回。

**事后候选检查 · v2**　共 4 份不同补丁，原流程试过 2 份，另外检查 2 份。0 份通过原测试，0 份同时通过补充验收。

### 035 · 私有镜像仓库的端口被误认成标签

**关键约束**　前缀里的端口分隔符和末段的标签分隔符含义不同。

参考位置 `image_reference.py:parse_image_ref`。按首个冒号切分镜像名称会把仓库端口误作标签起点，导致带端口的有效引用被拒绝。

[原始工程](../backend/benchmark/repos/035_image_reference/) · [独立验收](../backend/benchmark/acceptance/test_035.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=035)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=035&version=v2)|2|`image_reference.py:parse_image_ref` · `method` 回滚<br>`image_reference.py:ImageReference.render` · `boolean` 回滚（回归 2）<br>`image_reference.py:parse_image_ref` · `boolean` 回滚（回归 3）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=035&version=v3)|1|`image_reference.py:parse_image_ref` · `scope-separator` 通过|1/1|

**v2**　把空白检查改为整串匹配，又翻转默认值和摘要校验逻辑。这些修改发生在错误的切分之后。

**v3**　从前缀的尾部校验提取外层分隔符，保留外层路径，只在末段执行原分隔操作。

**补充检查覆盖的行为**　将端口、嵌套路径、默认标签、摘要、去重和非法标签组合测试。

**事后候选检查 · v2**　共 19 份不同补丁，原流程试过 3 份，另外检查 16 份。0 份通过原测试，0 份同时通过补充验收。

### 036 · 订阅关键词中的标点导致工单误报和漏报

**关键约束**　用户提供的关键词要逐个按字面解释，正则外围边界和长词优先仍有效。

参考位置 `keyword_watch.py:KeywordWatch.__init__`。编译匹配规则时把订阅短语中的标点当作正则语法，导致工单关键词无法按字面匹配。

[原始工程](../backend/benchmark/repos/036_keyword_watch/) · [独立验收](../backend/benchmark/acceptance/test_036.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=036)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=036&version=v2)|1|`ticket_digest.py:pending_alerts` · `presence` 回滚（回归 1）<br>`ticket_digest.py:pending_alerts` · `presence` 回滚（回归 1）<br>`keyword_watch.py:KeywordWatch.mentions` · `predicate` 回滚（回归 2）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=036&version=v3)|1|`keyword_watch.py:KeywordWatch.__init__` · `escape-components` 通过|1/1|

**v2**　首位命中模式构造函数，却去改工单过滤和去重。候选集缺少动态正则片段的转义。

**v3**　沿插值表达式追踪到模式拼接位置，只转义动态成员，保留外层正则语义。

**补充检查覆盖的行为**　混合管道符、反斜杠、未配对括号和长短重合的短语，核对原文拼写及拒绝误报。

**事后候选检查 · v2**　共 3 份不同补丁，原流程试过 3 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。

### 037 · 分页链接中的标点使同步任务中断

**关键约束**　引号或成对定界符内的分隔符属于数据，转义引号不会提前关闭字段。

参考位置 `link_fields.py:_parts`。拆分分页链接时把目标地址或带引号参数内的逗号和分号也当成分隔符，截断了有效内容。

[原始工程](../backend/benchmark/repos/037_pagination_links/) · [独立验收](../backend/benchmark/acceptance/test_037.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=037)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=037&version=v2)|未命中|`sync_pages.py:page_links` · `method` 回滚<br>`link_fields.py:_parts` · `split-once` 回滚<br>`link_fields.py:_parts` · `method` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=037&version=v3)|3|`link_fields.py:_parts` · `protected-delimiters` 通过|1/1|

**v2**　在外层关系词和分隔函数上改变切分方向与次数。无论从哪边切，缺少状态都不能判断是否处在引号内。

**v3**　从同一模块的成对首尾检查提取定界符，生成顺序扫描逻辑，跳过受保护片段。当前仅处理一层保护。

**补充检查覆盖的行为**　交叉组合带引号、反斜杠、尖括号的参数和包含多个分隔符的地址。

**事后候选检查 · v2**　共 6 份不同补丁，原流程试过 3 份，另外检查 3 份。0 份通过原测试，0 份同时通过补充验收。

### 038 · 派送线路无法关闭默认选项

**关键约束**　只有缺失与空值才继承默认值，零、空串和假值都是合法覆盖。

参考位置 `courier_rules.py:DeliveryPolicy.for_route`。按真假值判断是否继承账户设置，导致线路显式指定的零次重试、免签收和空前缀被覆盖。

[原始工程](../backend/benchmark/repos/038_dispatch_overrides/) · [独立验收](../backend/benchmark/acceptance/test_038.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=038)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=038&version=v2)|2|`courier_rules.py:DeliveryPolicy.for_route` · `boolean` 回滚（回归 4）<br>`courier_jobs.py:build_dispatch_job` · `arithmetic` 回滚（回归 3）<br>`courier_jobs.py:build_dispatch_job` · `arithmetic` 回滚（回归 3）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=038&version=v3)|2|`courier_rules.py:DeliveryPolicy.for_route` · `coalesce-none` 通过|1/1|

**v2**　旧规则不支持以函数调用作为回退左值。把或改为与，再改标签和重试次数计算，三轮都破坏已有测试。

**v3**　保存一次求值的结果，仅在结果为 None 时才计算回退项，避免重复读取。

**补充检查覆盖的行为**　穷举三个设置各四种输入状态的 64 种组合。

**事后候选检查 · v2**　共 3 份不同补丁，原流程试过 3 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。

### 039 · 多装卸口停用报告重复计算重叠时段

**关键约束**　必须在同组内合并相邻区间，最终列表仍按全局时间和代码排序。

参考位置 `dock_windows.py:consolidate`。合并停用时段时只检查上一条记录，其他装卸口的记录穿插其间会使同一装卸口的连续停用被拆开。

[原始工程](../backend/benchmark/repos/039_dock_outages/) · [独立验收](../backend/benchmark/acceptance/test_039.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=039)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=039&version=v2)|2|`dock_windows.py:consolidate` · `boolean` 回滚（回归 1）<br>`dock_windows.py:consolidate` · `boundary` 回滚<br>`dock_windows.py:consolidate` · `presence` 回滚（回归 3）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=039&version=v3)|1|`dock_windows.py:consolidate` · `group-before-fold` 通过|1/1|

**v2**　翻转分组与重叠条件、增减边界等号，仍无法让被其他组隔开的相邻记录相遇。

**v3**　从当前项与上一项的相等比较推导分组字段，将分组排序与最终展示排序分开。

**补充检查覆盖的行为**　在 24 批交错区间上，用离散分钟覆盖集合重建连续区间进行对照。

**事后候选检查 · v2**　共 8 份不同补丁，原流程试过 3 份，另外检查 5 份。0 份通过原测试，0 份同时通过补充验收。

### 040 · 工单通知仍发送给已取消的订阅

**关键约束**　新订阅要等下一轮，取消却要马上生效，重复注册的同一回调也彼此独立。

参考位置 `ticket_signals.py:Signal.publish`。批量通知只保存回调，轮到执行时无法识别本次已取消的订阅，仍会发送工单变更。

[原始工程](../backend/benchmark/repos/040_ticket_watchers/) · [独立验收](../backend/benchmark/acceptance/test_040.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=extension&version=v3&case=040)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=040&version=v2)|未命中|`ticket_board.py:TicketBoard.move` · `predicate` 回滚（回归 4）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=040&version=v3)|2|`ticket_signals.py:Signal.publish` · `live-snapshot` 通过|1/1|

**v2**　第二轮检索到发信函数，但唯一提案反转了业务状态比较。仅冻结回调值会丢失注册身份。

**v3**　冻结键值对，并在每次调用前复核注册键和对象身份。这里的取消语义与 032 不同。

**补充检查覆盖的行为**　同一回调注册两次，移除其中一个后重新注册并嵌套触发，核对内外两轮实际调用顺序。

**事后候选检查 · v2**　共 1 份不同补丁，原流程试过 1 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。

## 冻结后盲测

### 041 · 标签卷尾恰好容纳的最后一枚被漏算

**关键约束**　只在相邻标签之间留空，首尾仍需遵守打印机边距。

参考位置 `estimate.py:capacity`。用完整节距整除可印长度，给末枚标签也预留了间距，导致尾部足够放标签时少算一枚。

[原始工程](../backend/benchmark/blind_repos/041_label_stock/) · [独立验收](../backend/benchmark/acceptance/test_041.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=041)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=041&version=v2)|2|`estimate.py:capacity` · `ceil-div` 回滚（回归 2）<br>`estimate.py:capacity` · `arithmetic` 回滚（回归 2）<br>`estimate.py:capacity` · `arithmetic` 回滚（回归 2）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=041&version=v3)|2|`estimate.py:capacity` · `ceil-div` 回滚（回归 2）<br>`estimate.py:capacity` · `arithmetic` 回滚（回归 2）<br>`estimate.py:capacity` · `arithmetic` 回滚（回归 2）|无成功补丁|

**v2**　把整除改成向上取整、普通除法，再把标签宽度和间隙的相加改为相减，三次都破坏了原有用例。

**v3**　三次提案与 v2 相同。最后一枚不需要间隔，缺少对总长度与间隙数关系的推导，改变取整方向解决不了。

**补充检查覆盖的行为**　检查扣除边距后只能放一枚的卷、尾部余量小于间隙的卷以及需要的卷数。

**事后候选检查 · v3**　共 18 份不同补丁，原流程试过 3 份，另外检查 15 份。0 份通过原测试，0 份同时通过补充验收。

### 042 · 跨午夜值班的次日时段记到了错误日期

**关键约束**　跨午夜班次拆到对应的两个自然日，重叠时段只计一次。

参考位置 `schedule.py:staffed_intervals`。仅按开班星期筛选并将跨夜的凌晨区间也归入开班日，导致次日覆盖和重叠时长统计出错。

[原始工程](../backend/benchmark/blind_repos/042_depot_hours/) · [独立验收](../backend/benchmark/acceptance/test_042.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=042)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=042&version=v2)|1|`schedule.py:staffed_intervals` · `boundary` 回滚<br>`schedule.py:staffed_intervals` · `presence` 回滚<br>`schedule.py:staffed_intervals` · `predicate` 回滚（回归 2）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=042&version=v3)|1|`schedule.py:staffed_intervals` · `boundary` 回滚<br>`schedule.py:staffed_intervals` · `predicate` 回滚（回归 2）<br>`hours.py:daily_minutes` · `range-end` 回滚|无成功补丁|

**v2**　尝试包含结束边界、改变空判断与翻转起始星期，没把凌晨部分移交次日。

**v3**　先改比较符与星期条件，又放宽有效星期的范围。缺少按自然日拆段和周末环回的联动。

**补充检查覆盖的行为**　组合多个夜班与独立日班，核对周末跨日及同日上午和夜间的并集。

**事后候选检查 · v3**　共 9 份不同补丁，原流程试过 3 份，另外检查 6 份。0 份通过原测试，0 份同时通过补充验收。

### 043 · 更新书签分类后旧分类仍能搜到该书签

**关键约束**　保存新版本后，索引只包含当前标签，其他文章不受影响。

参考位置 `bookmarks.py:Shelf.save`。覆盖书签记录时只添加了新标签索引，旧标签中的文章键仍然保留。

[原始工程](../backend/benchmark/blind_repos/043_reading_shelf/) · [独立验收](../backend/benchmark/acceptance/test_043.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=043)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=043&version=v2)|1|无候选|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=043&version=v3)|1|`bookmarks.py:Shelf.save` · `reuse-inverse` 通过|1/1|

**v2**　第一位就是保存方法，但没有找到可用修改。

**v3**　识别对象已有的反向操作。覆盖同一主键前复用删除方法来撤销旧索引，再走原保存路径。首轮通过。

**补充检查覆盖的行为**　先删除部分标签，再删除全部标签，交替使用不同大小写查询。

**事后候选检查 · v3**　共 2 份不同补丁，原流程试过 1 份，另外检查 1 份。1 份通过原测试，1 份同时通过补充验收。 `reuse-inverse`（三轮内试过）的补充检查有 0/1 项失败。

### 044 · 调整租赁清单失败后原预订丢失

**关键约束**　修改失败应保留先前的订单和所有库存，成功修改可使用自己的原配额。

参考位置 `rentals.py:HireDesk.revise`。先取消旧订单再申请新库存，申请被拒后没有恢复原订单和对应的库存占用。

[原始工程](../backend/benchmark/blind_repos/044_gear_hire/) · [独立验收](../backend/benchmark/acceptance/test_044.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=044)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=044&version=v2)|3|`rentals.py:HireDesk.reserve` · `predicate` 回滚（回归 4）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=044&version=v3)|未命中|`inventory.py:Inventory.take` · `builtin` 回滚<br>`inventory.py:Inventory.take` · `boolean` 回滚<br>`inventory.py:Inventory.take` · `boundary` 回滚（回归 1）|无成功补丁|

**v2**　找到了修改方法，却把新预订的重号检查反转，已有预订的释放时机没有改变。

**v3**　三次都改库存扣减的校验，末轮才检索到修改入口。没有合成保留原预订、失败恢复和成功提交的事务。

**补充检查覆盖的行为**　在其他租户持有部分库存时先拒绝再接受修改，并检查不存在的预订不会凭空出现。

**事后候选检查 · v3**　共 8 份不同补丁，原流程试过 3 份，另外检查 5 份。0 份通过原测试，0 份同时通过补充验收。

### 045 · 取消一个头像请求导致其他等待者一起失败

**关键约束**　取消任意一个等待者不能中断其他请求共享的下载，成功结果仍要缓存。

参考位置 `portraits.py:PortraitStore.get`。多个请求直接等待同一个下载任务，取消单个请求时取消信号会传播到共享任务并中断其他等待者。

[原始工程](../backend/benchmark/blind_repos/045_artist_directory/) · [独立验收](../backend/benchmark/acceptance/test_045.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=045)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=045&version=v2)|1|`gallery.py:Gallery.card` · `method` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=045&version=v3)|1|`portraits.py:PortraitStore.get` · `predicate` 超时回滚（回归 4）<br>`portraits.py:PortraitStore.get` · `predicate` 超时回滚（回归 4）<br>`portraits.py:PortraitStore._settle` · `boolean` 回滚|无成功补丁|

**v2**　检索首位命中共享下载入口，却只调整了姓名的空白切分。

**v3**　前两次反转缓存命中条件，导致下载未按预期启动，等待超时。末轮修改完成回调，仍然允许外部取消传入共享任务。

**补充检查覆盖的行为**　撤销最先发起的请求，让另外两人先后加入，再读取缓存，检查实际下载次数。

**事后候选检查 · v3**　共 4 份不同补丁，原流程试过 3 份，另外检查 1 份。0 份通过原测试，0 份同时通过补充验收。其中 2 份超时。

### 046 · 上传中途失败后新采集的观测记录丢失

**关键约束**　上传失败或取消后保留未确认尾段和期间追加的记录，保持顺序及重复值。

参考位置 `outbox.py:Outbox.flush`。上传失败或取消时用旧批次未发送的尾段覆盖了等待列表，导致异步上传期间新录入的记录丢失。

[原始工程](../backend/benchmark/blind_repos/046_field_outbox/) · [独立验收](../backend/benchmark/acceptance/test_046.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=046)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=046&version=v2)|2|`outbox.py:Outbox.flush` · `boundary` 超时回滚（回归 4）<br>`outbox.py:Outbox.flush` · `arithmetic` 超时回滚（回归 4）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=046&version=v3)|1|`outbox.py:Outbox.flush` · `boundary` 超时回滚（回归 4）<br>`outbox.py:Outbox.flush` · `arithmetic` 超时回滚（回归 4）|无成功补丁|

**v2**　扩大循环上界又缩短切片，两次都让上传循环或等待无法正常结束。

**v3**　定位从第二位升到首位，仍尝试相同的两条修改。两次均超时回滚。失败处理要把未发送尾段与新队列合并，循环边界不是根因。

**补充检查覆盖的行为**　在第二批阻塞时追加同值与新值，取消后重发，逐批核对顺序和待发送队列。

**事后候选检查 · v3**　共 2 份不同补丁，原流程试过 2 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。其中 2 份超时。

### 047 · 曲目节拍数误接受布尔值

**关键约束**　节拍只接受范围内的整数或空值，布尔标记不得被解释成整数。

参考位置 `tracks.py:read_tempo`。布尔值在 Python 中也满足整数类型判断，因而 JSON 的 true 能以数值 1 通过节拍范围检查。

[原始工程](../backend/benchmark/blind_repos/047_setlist_import/) · [独立验收](../backend/benchmark/acceptance/test_047.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=047)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=047&version=v2)|3|`tracks.py:read_tempo` · `strict-int` 通过|1/1|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=047&version=v3)|1|`tracks.py:read_tempo` · `strict-int` 通过|1/1|

**v2**　参考函数排第三，但严格整数类型规则可以区分布尔值。第一轮通过。

**v3**　首位命中并复用严格类型检查。保持原本的范围校验，未改表示返场的布尔字段。

**补充检查覆盖的行为**　并列拒绝两个布尔值、零、小数与数字字符串，保留合法的整数和独立的布尔字段。

**事后候选检查 · v3**　共 11 份不同补丁，原流程试过 1 份，另外检查 10 份。1 份通过原测试，1 份同时通过补充验收。 `strict-int`（三轮内试过）的补充检查有 0/1 项失败。

### 048 · 货单带引号的字段被竖线错误拆分

**关键约束**　只在引号外识别列分隔符，保留字段空格并正确处理双引号转义。

参考位置 `pipe_format.py:fields`。逐行直接按竖线拆分再剥去首尾引号，无法区分带引号的分隔符，也无法还原成对的字面引号。

[原始工程](../backend/benchmark/blind_repos/048_crate_manifest/) · [独立验收](../backend/benchmark/acceptance/test_048.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=048)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=048&version=v2)|1|`pipe_format.py:fields` · `method` 回滚<br>`pipe_format.py:fields` · `boundary` 回滚<br>`manifest.py:read_manifest` · `boundary` 回滚（回归 1）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=048&version=v3)|1|`pipe_format.py:fields` · `split-once` 回滚（回归 4）<br>`pipe_format.py:fields` · `boundary` 回滚<br>`pipe_format.py:fields` · `method` 回滚|无成功补丁|

**v2**　改从右侧切分、引号长度边界和数量下限。没有解决哪些分隔符属于字段内容。

**v3**　尝试仅切一次、改变长度下限及右切分。与旧题 037 不同，这里还要识别成对双引号和字段完整性。

**补充检查覆盖的行为**　将竖线与字面双引号放在同一行，验证多列、未闭合引号的错误行号。

**事后候选检查 · v3**　共 11 份不同补丁，原流程试过 3 份，另外检查 8 份。0 份通过原测试，0 份同时通过补充验收。

### 049 · 明信片正文中的占位符样式文字被二次替换

**关键约束**　只展开原模板，插入的客户文本不再参与替换。

参考位置 `lettering.py:fill`。按字段顺序反复替换上一次生成的文本，使已插入的用户原文被后续字段当成模板再次展开。

[原始工程](../backend/benchmark/blind_repos/049_postcard_copy/) · [独立验收](../backend/benchmark/acceptance/test_049.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=049)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=049&version=v2)|2|`lettering.py:fill` · `arithmetic` 回滚（回归 5）<br>`lettering.py:fill` · `arithmetic` 回滚（回归 5）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=049&version=v3)|2|`lettering.py:fill` · `arithmetic` 回滚（回归 5）<br>`lettering.py:fill` · `arithmetic` 回滚（回归 5）|无成功补丁|

**v2**　把组成占位符的字符串加法当成数值运算，两次替换为减法都破坏五个原通过项。

**v3**　相同的两个候选仍被排在前面。语法检查不会拒绝字符串相减，生成器也没有提出基于原模板单次扫描的修改。

**补充检查覆盖的行为**　交换映射顺序并使用互相引用的值，检查卡片正反两面的结果。

**事后候选检查 · v3**　共 2 份不同补丁，原流程试过 2 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。

### 050 · 批量打包时重名副本占用了后续原始文件名

**关键约束**　保留各原始文件名的首次出现，忽略大小写，按上传顺序填入最小可用编号。

参考位置 `filenames.py:bundle_names`。给重复文件分配编号时只检查已输出的名称，导致提前占用后续原始文件名并触发连锁改名。

[原始工程](../backend/benchmark/blind_repos/050_proof_bundle/) · [独立验收](../backend/benchmark/acceptance/test_050.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=050)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=050&version=v2)|1|`filenames.py:bundle_names` · `predicate` 超时回滚（回归 6）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=050&version=v3)|1|`filenames.py:bundle_names` · `predicate` 超时回滚（回归 6）|无成功补丁|

**v2**　将查重循环的成员判断反转，循环无法正常退出，验证超时。

**v3**　沿用相同的错误谓词修改。当前的已用集合看不到尚未处理的文件名，必须保留后续原名才能正确编号。

**补充检查覆盖的行为**　验证编号空洞、各目录中的同名文件与点号开头的文件名。

**事后候选检查 · v3**　共 1 份不同补丁，原流程试过 1 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。其中 1 份超时。

### 051 · 小册子满版时多印一张纸

**关键约束**　每四页正好占一张双面纸，满版不补白，折叠顺序正确。

参考位置 `press.py:fold_order`。页数恰好是四的倍数时补白数量算成了四页，导致每个满版书帖多出一张纸。

[原始工程](../backend/benchmark/blind_repos/051_booklet_press/) · [独立验收](../backend/benchmark/acceptance/test_051.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=051)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=051&version=v2)|2|`press.py:fold_order` · `boundary` 回滚<br>`booklet.py:prepare` · `range-end` 回滚（回归 1）<br>`booklet.py:prepare` · `boundary` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=051&version=v3)|2|`booklet.py:prepare` · `range-end` 回滚（回归 1）<br>`press.py:fold_order` · `boundary` 回滚<br>`booklet.py:prepare` · `range-end` 回滚（回归 2）|无成功补丁|

**v2**　改变折页循环和分组范围，放宽或收紧参数边界，未修改补白数。

**v3**　三次尝试都围绕循环或页码范围。缺少整除时补零、其他情况补到下一倍数的完整余数约束。

**补充检查覆盖的行为**　检查两叠共二十四页的首尾纸张、总张数以及页码是否完整且唯一。

**事后候选检查 · v3**　共 24 份不同补丁，原流程试过 3 份，另外检查 21 份。0 份通过原测试，0 份同时通过补充验收。

### 052 · 连座推荐跨过已售座位或错过过道边座

**关键约束**　物理座位必须相邻，不能经过已售座位或跨过道，最后一席后有过道无妨。

参考位置 `booking.py:blocks`。对过滤后的空座列表直接取连续片段会跨过已售座位，且把末座后的过道也误判为组内隔断。

[原始工程](../backend/benchmark/blind_repos/052_theatre_seats/) · [独立验收](../backend/benchmark/acceptance/test_052.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=052)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=052&version=v2)|1|`booking.py:blocks` · `range-end` 回滚（回归 2）<br>`booking.py:blocks` · `remove-offset` 回滚（回归 1）<br>`booking.py:recommend` · `remove-offset` 回滚（回归 1）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=052&version=v3)|1|`booking.py:blocks` · `range-end` 回滚（回归 2）<br>`booking.py:blocks` · `remove-offset` 回滚（回归 1）<br>`booking.py:recommend` · `remove-offset` 回滚（回归 1）|无成功补丁|

**v2**　分别增减窗口终点并调整中心距离，仍然把筛掉已售座位后的连续下标当作物理相邻。

**v3**　提案与 v2 相同，未核对座号跨度，也没区分组内过道与末席之后的过道。

**补充检查覆盖的行为**　在同一行设置已售座位和过道，分别检查两人、三人、单人可行性。

**事后候选检查 · v3**　共 23 份不同补丁，原流程试过 3 份，另外检查 20 份。0 份通过原测试，0 份同时通过补充验收。

### 053 · 工具交接后仍留在原班组清单

**关键约束**　交接和归还要同时维护持有者与班组清单。

参考位置 `loans.py:LoanBook.assign`。交接时只更新了工具持有人并写入新班组，没有同步移除原班组清单中的工具编号。

[原始工程](../backend/benchmark/blind_repos/053_tool_crib/) · [独立验收](../backend/benchmark/acceptance/test_053.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=053)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=053&version=v2)|2|无候选|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=053&version=v3)|未命中|`loans.py:LoanBook.assign` · `negation` 回滚（回归 5）<br>`loans.py:LoanBook.release` · `negation` 回滚|无成功补丁|

**v2**　第一轮已检索到交接函数，没有生成候选。

**v3**　检索到交接和归还，但两次只反转空值检查。与 043 的独立标签索引不同，这里用嵌套集合与别名操作，没能识别归还方法是可复用的反向操作。

**补充检查覆盖的行为**　交接一圈后归还再发放，核对各班组对不同工具的持有情况。

**事后候选检查 · v3**　共 3 份不同补丁，原流程试过 2 份，另外检查 1 份。0 份通过原测试，0 份同时通过补充验收。

### 054 · 调音台撤销后通道设置和重做记录失真

**关键约束**　历史版本不得共享嵌套可变状态，撤销后提交新编辑需清空旧分支。

参考位置 `session.py:Session.edit`。草稿浅复制使通道和发送电平与历史记录共享，提交新编辑时又保留了旧分支的重做记录。

[原始工程](../backend/benchmark/blind_repos/054_mix_history/) · [独立验收](../backend/benchmark/acceptance/test_054.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=054)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=054&version=v2)|3|`session.py:Session.undo` · `negation` 回滚（回归 3）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=054&version=v3)|3|`session.py:Session.edit` · `deep-snapshot` 回滚<br>`session.py:Session.edit` · `combine-progress` 回滚（回归 4）<br>`session.py:Session.edit` · `method` 回滚（回归 4）|无成功补丁|

**v2**　参考函数排第三，唯一修改反转了撤销时的历史栈空判断。

**v3**　首轮将通道状态改为深拷贝，四项失败降到一项，仍缺清空重做分支。随后将追加单项误改为批量扩展，组合提案和单独提案均未通过。

**补充检查覆盖的行为**　连续撤销后部分重做，再编辑并撤销，同时检查多步未来记录被清空。

**事后候选检查 · v3**　共 6 份不同补丁，原流程试过 3 份，另外检查 3 份。0 份通过原测试，0 份同时通过补充验收。

### 055 · 关闭一个视窗会中断其他视窗的地图绘制

**关键约束**　同图块等待者共享绘制，关闭其中一个只取消自己的请求。

参考位置 `flights.py:Flights.run`。多个视窗直接等待同一个绘制任务，任何一个等待者被取消时都会把取消传给共享任务。

[原始工程](../backend/benchmark/blind_repos/055_tile_viewers/) · [独立验收](../backend/benchmark/acceptance/test_055.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=055)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=055&version=v2)|1|`flights.py:Flights.run` · `boolean` 超时回滚（回归 5）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=055&version=v3)|1|`flights.py:Flights.run` · `boolean` 超时回滚（回归 5）|无成功补丁|

**v2**　把任务不存在或已完成改成两者同时成立，等待绘制开始的测试超时。

**v3**　重复了同一项布尔替换。是否需要创建新任务和取消能否传递是两个不同问题，修改创建条件无助于隔离取消。

**补充检查覆盖的行为**　三个视窗中取消后来加入的一人，核对其他人的返回值及绘制次数。

**事后候选检查 · v3**　共 2 份不同补丁，原流程试过 1 份，另外检查 1 份。0 份通过原测试，0 份同时通过补充验收。其中 1 份超时。

### 056 · 门店菜单刷新后被迟到的旧响应覆盖

**关键约束**　门店菜单失效后，迟到的旧响应不能回填旧值或删除新任务，其他门店不变。

参考位置 `menu_cache.py:MenuCache._download`。发布操作移除旧请求后，迟到的旧任务仍写回菜单并删除同一门店语言组合下的新请求记录。

[原始工程](../backend/benchmark/blind_repos/056_menu_board/) · [独立验收](../backend/benchmark/acceptance/test_056.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=056)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=056&version=v2)|2|`menu_cache.py:MenuCache.get` · `predicate` 超时回滚（回归 5）<br>`menu_cache.py:MenuCache.get` · `predicate` 超时回滚（回归 5）<br>`board.py:MenuBoard.browse` · `method` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=056&version=v3)|未命中|`menu_cache.py:MenuCache.invalidate` · `predicate` 超时回滚（回归 5）<br>`menu_cache.py:MenuCache._download` · `task-ownership` 通过|1/1|

**v2**　两次翻转缓存和在途任务的成员条件，均超时，又尝试改变语言标记的小写转换。

**v3**　首轮反转失效范围导致超时，回滚后识别到任务所有权关系。第二轮在回写和清理两个位置检查当前任务仍拥有该槽位，通过全部原测试。

**补充检查覆盖的行为**　让旧请求在下一代仍未完成时返回，第三个请求必须继续共享下一代任务。

**事后候选检查 · v3**　共 5 份不同补丁，原流程试过 2 份，另外检查 3 份。1 份通过原测试，1 份同时通过补充验收。其中 3 份超时。 `task-ownership`（三轮内试过）的补充检查有 0/1 项失败。

### 057 · 章节时间码的小数秒被读成整毫秒

**关键约束**　一至三位十进制小数都按秒换算为毫秒。

参考位置 `timecode.py:milliseconds`。时间码小数部分被直接作为整数毫秒相加，导致十分秒和百分秒的章节位置提前。

[原始工程](../backend/benchmark/blind_repos/057_chapter_cues/) · [独立验收](../backend/benchmark/acceptance/test_057.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=057)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=057&version=v2)|1|`timecode.py:milliseconds` · `boolean` 回滚（回归 5）<br>`timecode.py:milliseconds` · `preserve-falsy` 回滚<br>`chapters.py:chapters` · `boundary` 回滚（回归 1）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=057&version=v3)|1|`timecode.py:milliseconds` · `boolean` 回滚（回归 5）<br>`chapters.py:chapters` · `boundary` 回滚（回归 1）<br>`chapters.py:chapters` · `arithmetic` 回滚（回归 1）|无成功补丁|

**v2**　反转默认值逻辑、保留假值、调整章节顺序边界，都没改变小数位的计量单位。

**v3**　首轮只改默认值，之后改章节排序和列表拼接。缺少按小数位数缩放的操作，最后一轮甚至尝试列表减法。

**补充检查覆盖的行为**　检查混合精度的相邻章节及不同写法表示的同一时间点。

**事后候选检查 · v3**　共 17 份不同补丁，原流程试过 3 份，另外检查 14 份。0 份通过原测试，0 份同时通过补充验收。

### 058 · 展签导入拆散含分号和双引号的作品名

**关键约束**　引号内保留分号、等号和空白，连续双引号还原为一个字面引号。

参考位置 `fields.py:read_fields`。按所有分号直接分段会拆散带引号的字段，去掉外层引号后也没有还原成对转义的双引号。

[原始工程](../backend/benchmark/blind_repos/058_museum_cards/) · [独立验收](../backend/benchmark/acceptance/test_058.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=058)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=058&version=v2)|1|`fields.py:read_fields` · `method` 回滚<br>`fields.py:read_fields` · `split-once` 回滚（回归 1）<br>`fields.py:read_fields` · `boundary` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=058&version=v3)|1|`fields.py:read_fields` · `boundary` 回滚<br>`fields.py:read_fields` · `method` 回滚<br>`fields.py:read_fields` · `boolean` 回滚（回归 1）|无成功补丁|

**v2**　尝试右切分、只切一次和引号长度边界，仍未分辨引号是否已闭合。

**v3**　调整长度、字段名称归一化和引号检查的布尔条件，没改变切分顺序，也没有还原转义。

**补充检查覆盖的行为**　组合多个带引号的字段，检查标题尾部转义和带分隔符的未闭合字段。

**事后候选检查 · v3**　共 15 份不同补丁，原流程试过 3 份，另外检查 12 份。0 份通过原测试，0 份同时通过补充验收。

### 059 · 打印店顾客账单的半分金额舍入有误

**关键约束**　票据按明细四舍五入，负半分也远离零，库存仍按合计取偶。

参考位置 `receipt.py:PrintLine.charge`。顾客账单复用了库存余额的半分取偶规则，使部分正负明细在恰好半分时向零舍入。

[原始工程](../backend/benchmark/blind_repos/059_print_charges/) · [独立验收](../backend/benchmark/acceptance/test_059.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=059)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=059&version=v2)|未命中|无候选|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=059&version=v3)|2|`receipt.py:PrintLine.charge` · `arithmetic` 回滚（回归 2）|无成功补丁|

**v2**　没找到负责明细收费的参考函数，也没生成候选。

**v3**　检索到计价方法，但只把单价乘份数改为除法。需要区分票据与库存的舍入契约，无法从一个算术运算符推出。

**补充检查覆盖的行为**　在混合账单中覆盖负数、分数费率和半分，并对比相同费率下库存与票据的差异。

**事后候选检查 · v3**　共 1 份不同补丁，原流程试过 1 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。

### 060 · 局部修改通知设置时丢失同组偏好

**关键约束**　局部编辑只改显式提供的字段，包括假值与空值，完整导入使用原有默认规则。

参考位置 `notifications.py:NotificationSettings.edit`。局部编辑会丢弃显式提交的假值并整体替换摘要设置，导致关闭邮件和清空页脚无效，未提交的子字段也被重置。

[原始工程](../backend/benchmark/blind_repos/060_notification_edits/) · [独立验收](../backend/benchmark/acceptance/test_060.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=060)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=060&version=v2)|1|无候选|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=060&version=v3)|1|`preferences.py:Preferences.__post_init__` · `boolean` 回滚（回归 6）<br>`preferences.py:Preferences.__post_init__` · `negation` 回滚（回归 6）|无成功补丁|

**v2**　检索到更新入口，没有可用提案。

**v3**　没有改编辑入口，反而两次修改了页脚的类型校验，并破坏已有通过项。这里应区分键缺失与显式假值，同时保留嵌套设置。

**补充检查覆盖的行为**　连续改午夜时间和语言后再做全量导入，对比保留值与恢复默认值。

**事后候选检查 · v3**　共 3 份不同补丁，原流程试过 2 份，另外检查 1 份。0 份通过原测试，0 份同时通过补充验收。

### 061 · 标签排版漏算贴边的最后一行或一列

**关键约束**　间隙只发生在两张标签之间，边缘刚好贴合应计入。

参考位置 `imposition.py:fit_axis`。排版按每张标签都带尾部间距计算占用长度，导致最后一张刚好贴边时被少算。

[原始工程](../backend/benchmark/blind_repos/061_sheet_labels/) · [独立验收](../backend/benchmark/acceptance/test_061.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=061)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=061&version=v2)|3|`stock.py:Size.inset` · `arithmetic` 回滚<br>`stock.py:Size.inset` · `arithmetic` 回滚<br>`stock.py:Size.inset` · `arithmetic` 回滚（回归 4）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=061&version=v3)|2|`imposition.py:arrange` · `boundary` 回滚（回归 4）<br>`imposition.py:arrange` · `builtin` 回滚（回归 1）<br>`imposition.py:fit_axis` · `ceil-div` 回滚（回归 2）|无成功补丁|

**v2**　首轮已检索到轴向容量计算，却三次只改了边距表达式。

**v3**　先排除零间距，又把选择最多布局改为最少，最后改向上取整。与 041 相同，尾部不留空并不意味着剩余任何长度都能再放一枚。

**补充检查覆盖的行为**　验证旋转后刚好容纳与差一毫米两种情况，并使用比标签还大的间距。

**事后候选检查 · v3**　共 14 份不同补丁，原流程试过 3 份，另外检查 11 份。1 份通过原测试，0 份同时通过补充验收。 `arithmetic`（仅事后测试）的补充检查有 2/2 项失败。

### 062 · 水表回零时跨时段用量分摊偏高

**关键约束**　先恢复回零后的真实增量，再按时间比例分摊，区间可加。

参考位置 `consumption.py:volume`。先将带符号的表差按区间占比分摊再补入整圈读数，导致只覆盖部分回零时段时用量偏大。

[原始工程](../backend/benchmark/blind_repos/062_register_usage/) · [独立验收](../backend/benchmark/acceptance/test_062.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=062)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=062&version=v2)|1|`meter_log.py:MeterLog.__init__` · `builtin` 回滚<br>`meter_log.py:MeterLog.__init__` · `builtin` 回滚（回归 1）<br>`consumption.py:volume` · `boundary` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=062&version=v3)|1|`consumption.py:volume` · `boundary` 回滚<br>`consumption.py:volume` · `boundary` 回滚（回归 1）<br>`meter_log.py:MeterLog.__init__` · `builtin` 回滚|无成功补丁|

**v2**　两次改输入合法性，一次改重叠区间下限，均未改变回零修正的顺序。

**v3**　命中计量位置后尝试把零差视作回零，又修改样本检查。缺的是在乘以覆盖比例前先还原跨圈增量。

**补充检查覆盖的行为**　用分数核对两端都有回零的跨区间、局部时段及完整范围。

**事后候选检查 · v3**　共 13 份不同补丁，原流程试过 3 份，另外检查 10 份。0 份通过原测试，0 份同时通过补充验收。

### 063 · 字幕修改污染已保存的历史版本

**关键约束**　历史版本不能与正在编辑的字幕共用可变条目。

参考位置 `history.py:Checkpoints.save`。保存时仅固定了字幕条目的顺序，仍与当前轨道共用可变条目，后续文字或时间修改会污染历史版本。

[原始工程](../backend/benchmark/blind_repos/063_caption_history/) · [独立验收](../backend/benchmark/acceptance/test_063.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=063)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=063&version=v2)|1|`captions.py:Track.append` · `boundary` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=063&version=v3)|2|`captions.py:Track.shift` · `builtin` 回滚<br>`captions.py:Track.shift` · `boundary` 回滚<br>`captions.py:Track.shift` · `arithmetic` 回滚（回归 1）|无成功补丁|

**v2**　已经检索到保存方法，但唯一补丁改在添加字幕时的重叠检查。

**v3**　三次都改移动字幕时间的校验。把列表变成元组并没有复制元素，这种别名关系没触发深拷贝候选。

**补充检查覆盖的行为**　从已保存版本另开分支，继续分别修改文字、时间和条目数，再重读两份历史。

**事后候选检查 · v3**　共 6 份不同补丁，原流程试过 3 份，另外检查 3 份。0 份通过原测试，0 份同时通过补充验收。

### 064 · 移库失败后库存丢失且原单号无法重试

**关键约束**　移库失败不得消耗单号或库存，成功的单号不得重复执行。

参考位置 `transfers.py:TransferDesk.move`。移库在校验完成前就登记单号并扣减来源库存，目标货架拒收时既丢失库存又使重试被当作重复单。

[原始工程](../backend/benchmark/blind_repos/064_rack_transfers/) · [独立验收](../backend/benchmark/acceptance/test_064.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=064)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=064&version=v2)|1|`transfers.py:TransferDesk.move` · `predicate` 回滚（回归 5）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=064&version=v3)|1|`transfers.py:TransferDesk.move` · `predicate` 回滚（回归 5）<br>`racks.py:Rack.take` · `boolean` 回滚<br>`racks.py:Rack.take` · `boundary` 回滚|无成功补丁|

**v2**　翻转已完成单号判断，让首次提交被当成重复单，破坏五个原通过项。

**v3**　除相同的首轮错误外又改了来源货架的数量检查。操作次序、目标拒收后的恢复与成功去重必须共同满足。

**补充检查覆盖的行为**　连续两次拒绝后释放空间、重新执行并重放同一单号，核对各货架数量。

**事后候选检查 · v3**　共 8 份不同补丁，原流程试过 3 份，另外检查 5 份。0 份通过原测试，0 份同时通过补充验收。

### 065 · 取消一个试听请求会中断其他人的同一任务

**关键约束**　单个预览请求被取消时，底层渲染仍服务其他等待者，同一预览只渲染一次。

参考位置 `singleflight.py:SharedJobs.run`。等待者直接等待共享渲染任务，取消其中一个请求会把取消信号传给底层任务，其他请求随之失败。

[原始工程](../backend/benchmark/blind_repos/065_preview_jobs/) · [独立验收](../backend/benchmark/acceptance/test_065.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=065)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=065&version=v2)|未命中|`previews.py:PreviewDesk.preview` · `method` 回滚|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=065&version=v3)|2|`previews.py:PreviewDesk.preview` · `method` 回滚<br>`singleflight.py:SharedJobs._finished` · `negation` 回滚|无成功补丁|

**v2**　未检索到共享执行方法，只调整了音频编码名的大小写转换。

**v3**　首轮检索到执行方法，但改的是编码名与完成回调。取消在等待时已传入渲染任务，到完成回调时已无法补救。

**补充检查覆盖的行为**　取消后来加入的请求，再加入第三个等待者，核对最初与最后的结果和渲染次数。

**事后候选检查 · v3**　共 3 份不同补丁，原流程试过 2 份，另外检查 1 份。0 份通过原测试，0 份同时通过补充验收。其中 1 份超时。

### 066 · 站点缓存清除后旧班次仍会覆盖新数据

**关键约束**　站点清除之后，旧请求只能交付给原调用者，不得回写新缓存。

参考位置 `board.py:DepartureBoard.departures`。异步查询完成后未判断等待期间站点是否被清除，旧响应会重新写入缓存甚至覆盖清除后的新班次。

[原始工程](../backend/benchmark/blind_repos/066_departure_board/) · [独立验收](../backend/benchmark/acceptance/test_066.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=066)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=066&version=v2)|1|`board.py:DepartureBoard.departures` · `predicate` 超时回滚（回归 4）<br>`board.py:DepartureBoard.clear_station` · `predicate` 回滚（回归 1）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=066&version=v3)|1|`board.py:DepartureBoard.departures` · `predicate` 超时回滚（回归 4）|无成功补丁|

**v2**　反转缓存命中条件导致超时，又反转了站点清除范围。

**v3**　反转命中条件后超时，没能生成其他候选。与 056 不同，这里没有现存的任务登记表可供比对，需要显式记录失效边界。

**补充检查覆盖的行为**　交错两个站点的在途任务，反复清除一个站点，验证另一个站点的缓存及总调用数。

**事后候选检查 · v3**　共 1 份不同补丁，原流程试过 1 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。其中 1 份超时。

### 067 · 不足一分钟的负计时调整被算成加时

**关键约束**　负号覆盖整段时长，分钟为零时也要保留符号。

参考位置 `adjustments.py:seconds`。分钟字段先转成整数使负零丢失符号，随后按分钟正负决定秒数方向，导致不足一分钟的减时变成加时。

[原始工程](../backend/benchmark/blind_repos/067_race_adjustments/) · [独立验收](../backend/benchmark/acceptance/test_067.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=067)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=067&version=v2)|1|`adjustments.py:seconds` · `boundary` 回滚（回归 1）<br>`results.py:Result.adjusted` · `boundary` 回滚<br>`results.py:Result.adjusted` · `arithmetic` 回滚（回归 1）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=067&version=v3)|1|`adjustments.py:seconds` · `boundary` 回滚（回归 1）<br>`results.py:Result.adjusted` · `arithmetic` 回滚（回归 1）<br>`adjustments.py:seconds` · `arithmetic` 回滚（回归 2）|无成功补丁|

**v2**　把零分钟统一当成负号，又改最终成绩下限和加减方向，影响了正常正值。

**v3**　同样在数值比较和算术符号中搜索。分钟转整数后原始负号已丢失，不能靠零的比较还原。

**补充检查覆盖的行为**　覆盖补零、外部空白、连续减到零与调整后成绩为负的错误分支。

**事后候选检查 · v3**　共 5 份不同补丁，原流程试过 3 份，另外检查 2 份。0 份通过原测试，0 份同时通过补充验收。

### 068 · 词条导入把引号内的井号误判为行尾注释

**关键约束**　只有引号外的井号起始注释，引号内可含逗号、井号和双引号。

参考位置 `entries.py:read_entries`。导入时在识别带引号的 CSV 字段之前就按首个井号截断整行，导致标签中的井号和后续内容被误删。

[原始工程](../backend/benchmark/blind_repos/068_glossary_import/) · [独立验收](../backend/benchmark/acceptance/test_068.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=068)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=068&version=v2)|1|`entries.py:read_entries` · `negation` 回滚（回归 5）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=068&version=v3)|1|`entries.py:read_entries` · `negation` 回滚（回归 5）|无成功补丁|

**v2**　只将空行判断取反，五个已有通过项被破坏。

**v3**　同样只提出空判断取反。输入在 CSV 解析之前已经被截断，应在判断注释开始时保留引号状态。

**补充检查覆盖的行为**　把双引号转义、井号和行末注释放在一起，未闭合字段仍要标注行号。

**事后候选检查 · v3**　共 1 份不同补丁，原流程试过 1 份，另外检查 0 份。0 份通过原测试，0 份同时通过补充验收。

### 069 · 月度配送经过短月后日期持续提前

**关键约束**　每个周期都依据原订阅日计算，经过短月后不能永久提前。

参考位置 `subscriptions.py:delivery_dates`。每期以前一期已截短的配送日期为基准，经过短月后丢失了最初约定的配送日。

[原始工程](../backend/benchmark/blind_repos/069_delivery_dates/) · [独立验收](../backend/benchmark/acceptance/test_069.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=069)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=069&version=v2)|2|`calendar_months.py:shift_month` · `remove-offset` 回滚（回归 3）<br>`subscriptions.py:upcoming` · `boundary` 回滚<br>`calendar_months.py:shift_month` · `arithmetic` 回滚（回归 1）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=069&version=v3)|2|`calendar_months.py:shift_month` · `remove-offset` 回滚（回归 3）<br>`subscriptions.py:upcoming` · `boundary` 回滚<br>`calendar_months.py:shift_month` · `builtin` 回滚（回归 3）|无成功补丁|

**v2**　更改月份偏移、当天过滤和年份计算，没修改生成下一期所用的基准日期。

**v3**　第三次又用最大值替换月末裁剪的最小值。局部的月底裁剪本身合理，问题出在生成序列时复用已经裁短的日期。

**补充检查覆盖的行为**　跨越闰年二月检查季度配送，并验证从闰日起订满四年后的日期。

**事后候选检查 · v3**　共 12 份不同补丁，原流程试过 3 份，另外检查 9 份。0 份通过原测试，0 份同时通过补充验收。

### 070 · 标本按重量降序浏览时缺失值置顶且同重顺序颠倒

**关键约束**　降序只改变重量方向，未称重仍居末，同重按名称和编号升序。

参考位置 `catalog.py:browse`。降序浏览时反转了包含缺失标志、重量、名称和编号的整个排序键，连带改变了缺失值位置与同重条目的顺序。

[原始工程](../backend/benchmark/blind_repos/070_specimen_catalog/) · [独立验收](../backend/benchmark/acceptance/test_070.py) · [打开本题](https://eason20050822.github.io/repopilot-coding-agent/#/eval?group=blind&version=v3&case=070)

|版本与回放|首次检索排名|提案顺序与结果|补充验收通过|
|---|---:|---|---:|
|[v2](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=070&version=v2)|1|`catalog.py:browse` · `boolean` 回滚（回归 1）<br>`catalog.py:browse` · `preserve-falsy` 回滚<br>`catalog.py:browse` · `remove-offset` 回滚（回归 3）|无成功补丁|
|[v3](https://eason20050822.github.io/repopilot-coding-agent/#/repair?case=070&version=v3)|1|`catalog.py:browse` · `boundary` 回滚（回归 2）<br>`catalog.py:browse` · `boundary` 回滚<br>`specimens.py:Specimen.__post_init__` · `boundary` 回滚（回归 1）|无成功补丁|

**v2**　尝试修改重量的空值回退和分页偏移，仍对整个排序键统一反转。

**v3**　首位命中浏览函数后只改页码、分页大小和重量下限。需要只对重量改变方向，保留缺失标志和同重次序。

**补充检查覆盖的行为**　在两个方向分页遍历同重与缺失条目，对比拼接后的全局顺序。

**事后候选检查 · v3**　共 12 份不同补丁，原流程试过 3 份，另外检查 9 份。0 份通过原测试，0 份同时通过补充验收。
