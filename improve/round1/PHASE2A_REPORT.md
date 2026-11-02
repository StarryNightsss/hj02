# 第二阶段A完成记录

日期：2026-11-02。

## 范围与结论

- 本轮仅实施N01、N02、N03，不实施B部分的判官、动作模板与质量策略优化，也不实施C部分的统计公式与数据结构重构。
- 代码、离线回归和编译检查已完成，可将A部分收尾，等待组内审阅后进入B。
- **没有运行样本、API自检或B0/B1真实实验；新增API调用为0。**
- 测试期间网络连接被autouse fixture拦截，后端全部使用替身。
- 第一阶段工作区未提交，本次继续在其基础上修改；未自动创建Git提交。

## N01：公共验收与最终结果绑定

### 问题

loop与基线分别维护验收逻辑，all([])等情况可能被误判通过；最终图片重复出现时，缺少明确选中记录。

### 代码位置与实现

| 位置 | 修改 |
|---|---|
| `src/verifier/acceptance.py`（新增） | assess统一检查非空约束、合法ID、唯一性、判定ID集合与数量、合法三态；区分判定完整性与全部满足。 |
| 同文件 `final_selection` | 最终图必须对应保存候选；重复图片采用最新匹配记录，找不到则明确失败，不使用其他图片兜底。 |
| `src/agent/harness.py` | loop/rule共用验收；解析为空时不生成图片；运行收尾绑定最终图片、选中记录和判定，异常路径也保持一致。 |
| `src/agent/runstate.py` | 新增selected_round_id、final_verdicts、final_validation并保存事件。 |
| `scripts/runbaseline.py`、`tools/oneprompt.py` | B0/B1入口使用同一最终选择函数；失败轨迹明确为不接受。保存round_id与最终验收原因。 |
| `src/baselines/baselines.py` | 不完整判定的候选不可被选中，记录candidate_unverified；没有完整候选时报verify_failed。 |

### 验收

离线验证空约束/空判定、漏项、未知ID、重复约束/判定ID、非法状态、对象/字典两种输入、重复图片最新引用、缺失引用、两种Agent模式和单样本基线入口。原有成功后停止测试继续通过。

## N02：完整事件与故障恢复

### 问题

之前只保存最终工具结果，成功重试前的失败、未知工具、异常中断容易缺失；图片下载异常还可能阻止轨迹保存。

### 代码位置与实现

| 位置 | 修改 |
|---|---|
| `src/core/ledger.py` | 统一事件序号、相对时间和请求/调用快照。 |
| `src/core/execution.py` | 记录图像请求开始、成功、失败、超预算拒绝，包含耗时、参数、结果和稳定错误码。 |
| `src/agent/loop.py` | 工具历史实时绑定Workspace；记录决策、未知工具/非法调用、逐次工具尝试、成功重试前的失败和最终结果；异常前已发生的动作不丢失。 |
| 同文件 `_restore` | 手动回滚、退化回滚和未验证图恢复共用同步逻辑，恢复图片、完整反馈、成功标志及策略状态。 |
| `src/agent/harness.py` | 记录阶段耗时、未验证候选、run异常、最终选图；异常后交付已验证候选并同步反馈。 |
| 同文件 `save` | 先原子写入轨迹检查点，再下载图片并更新；下载异常记录mirror_failed，下载未得到文件记录artifact_missing；落盘失败显式抛save_failed。 |
| `src/core/errors.py` | requests的Timeout/ConnectionError与内置传输错误采用相同可重试分类。 |

### 验收与限制

- 离线覆盖失败后成功、预算内失败、未知工具、异常中断、手动/自动/未验证图恢复后预算耗尽、恢复回调异常、下载异常及原子写入失败。
- 恢复已缓存图片不会额外调用判官；测试核对判官调用数。
- 如果磁盘本身无法写入，无法保证把save_failed事件写回同一故障位置；该事件保留在账本内存中，并明确向调用方抛错，不伪装保存成功。
- 未验证候选的图片地址、参数和失败原因保存在事件中，不将其当成已验证候选参与排名；不承诺故障图片一定下载成功。

## N03：单一图像预算执行入口

### 问题

第一阶段虽然统一计数口径，但Agent/基线仍有不同预占实现，LoopPolicy也有可独立变化的操作计数。

### 代码位置与实现

| 位置 | 修改 |
|---|---|
| `src/core/execution.py` | ImageExecutor成为统一预占入口；bind_executor复用已有实例，不嵌套、不额外补充预算，必要时收紧上限。空/非法图像结果作为失败尝试。 |
| `src/baselines/baselines.py` | 生成改走同一执行器，取消独立的图像额度占用分支；保留各自有限重试策略，但每次请求都消耗同一权威账本。 |
| `src/agent/tools/base.py`、`builtin.py` | 标注工具是否已经通过共享图像执行器，避免双重预占。 |
| `src/agent/loop.py` | 正常Agent工具复用执行器；独立工具执行也经过同一入口。操作数仅由账本派生。 |
| `src/agent/loop_policy.py` | 预算检查和耗尽判断读取执行器remaining；actions不再拥有独立的生产预算权限。 |
| `src/agent/harness.py` | 通过bind_executor绑定任务，已有执行器不重复包装。 |
| `src/core/rundir.py` | 新运行的implementation_round标记为phase2a_reliable_execution；不修改历史运行元数据。 |

### 验收

相同首次失败序列分别用于B0、B1、loop和rule替身；检查物理请求数、账本和事件一致。覆盖0/1剩余额度、最后额度重试、已有执行器不扩额、B0不能借用更多额度及Harness不重复包装。

## 测试与检查结果

- **227项pytest通过**，第一阶段基线为193项，新增A部分34项回归。
- 测试源码：`tests/test_phase2a.py`。
- 网络拦截：`tests/conftest.py`，自动阻止socket connect/connect_ex。
- 原始测试日志：[PHASE2A_TEST_RESULTS.txt](PHASE2A_TEST_RESULTS.txt)。
- 命令：`.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp .test_tmp_phase2a_accepted --tb=short`。
- 源码compileall与git diff --check通过；没有安装依赖或联网下载工具。
- 本地未安装ruff，因此不声称已运行ruff检查。
- outputs/runs仍只有既有两次单样本结果，本轮没有新增真实运行目录，也没有更改旧轨迹。

## 结果分析与下一步

1. A部分改善的是执行正确性、故障证据和验收一致性；不能据离线测试宣称图像质量提高。
2. B部分N04～N09仍未完成：尤其应先人工标注已有图片，分析数量漏判和追赶条件，再调整编辑策略。
3. C部分N10～N12仍未完成：新轨迹已有明确最终引用，但评测读取器尚未接入；失败分母、效率公式、深层冻结与哈希仍待处理。
4. 本轮未改变判官规则，也未自动进入B/C或发起样本测试。下一步先组内审阅本报告和方案，再推进B。
