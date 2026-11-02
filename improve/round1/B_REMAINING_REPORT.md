# B部分剩余项实施记录

日期：2026-11-02。范围：N09、N05、N06、N07b。状态：机制实现与离线验收完成；真实视觉效果待验证。

## 修改位置与对应内容

| 代码位置 | 修改内容 | 原问题及原因 |
|---|---|---|
| src/agent/runstate.py::Round / Workspace.record_transition / snapshot | 独立quality及final_quality；动作转换保存实际输入输出、前后判定、状态、目标进展、退化 | 候选判定与动作需要明确对应，不能靠轮号推测；任务与画质分开 |
| src/agent/harness.py::_run_rule_loop / _step | 初图r0；动作执行后验证并记录后续轮；最后一次请求也验证；执行边界统一grounded_edit；改写评分归属实际输出 | 原rule动作是下一步，loop动作是当前图来源；末次图可能未判定；诊断自由文本可覆盖目标 |
| src/agent/loop.py::_call_tool / _track_progress | 成功、失败、未验证逻辑动作写入同一转换格式；先冻结实际父图判定，支持非当前父图与同URL | 回滚分支不能用最近轮当父图；回调可能修改状态，需提前保存before |
| src/agent/strategy/rule.py::_stuck / _resample_useless / _edit | 新轨迹以真实前后证据判断停滞，考虑退化；只看最近一次重采样结果；LLM诊断仅作建议 | 历史任意一次成功不应永久允许无效重采样；分数波动不是充分收益证据 |
| src/agent/diagnosis.py；modules/verify_diagnose.py；harness.py::_diagnosis_view | 增加difficulty/confidence/recommendation/evidence；去掉雕塑绝对判断；校验LLM数值和bool；历史无收益建议换路 | 失败类型不等于修复难度；置信度是启发式，不能宣称已校准 |
| src/skills/diagnose/rootcause/SKILL.md及references/localizability.md | 同步多维诊断语义，false仅路线偏好；保留不确定性 | 原技能要求“只看bool”“拿不准就false”，与新机制冲突 |
| src/agent/instructions.py::grounded_edit / validate_details | details枚举：pose、spacing、orientation、identity；冻结目标及非目标约束保护；允许必要位移 | 增强表达又不放开任意动作改写；不将左右方向写成可覆盖目标的自由参数 |
| src/agent/tools/base.py、builtin.py；loop_policy.py；tool-guide/SKILL.md | 嵌套参数校验、工具菜单、执行细节、去重与历史记录；细节变化不清空策略失败上限 | 参数应在请求前拒绝；不能通过换细节绕过预算或停滞限制 |
| src/verifier/quality.py；src/skills/verify/quality/SKILL.md | 可选质量复核：实例完整、结构一致、伪影、清晰度；严格解析；失败预占、不重试、同图缓存 | 可见结构缺陷不一定属于原始任务约束；需要独立记录与独立成本 |
| src/verifier/ranking.py | 同任务完成度/退化程度的候选组均有有效同协议质量时才比较，再比较目标局部证据和分数 | 未评估不能算完美也不能直接判差；任务表现优先于质量信号 |
| src/baselines/baselines.py；scripts/runbaseline.py；tools/oneprompt.py | 可选共享质量复核与排序，基线保存实际选中候选及质量字段；未开启保持原best-of-N选择行为 | 后续比较需统一质量口径，保存入口不能重新用旧排序覆盖结果 |
| config/config.yaml、config.rule.yaml；src/core/rundir.py | quality默认关闭且max_calls=0；实现轮次标识更新 | 禁止隐式增加API成本；记录后续运行对应的机制版本 |
| tests/test_bremaining.py及既有相关回归 | 新增38项测试；更新雕塑判断、展示标签及技能总数的旧断言 | 验证行为变化及错误分支，保留其余已有回归 |

## 默认行为与调用成本

两份配置均为agent.quality.enabled=false、max_calls=0，默认没有额外质量请求。
显式开启后，每个prompt有独立max_calls上限；请求前占用，失败也消耗额度，不自动重试。
质量请求进入LLM账本及quality_started/finished事件，不占用图像生成预算；已有图像预算不增加。
同一运行同URL缓存结果；不同URL不自动认定为相同图片。额度用尽记为未评估。

任务accepted与final_quality分别保存，质量不偷偷改写任务通过率。质量组内比较需要所有候选可比较，因此小额度不保证质量信号参与最终排序。质量复核器仍是模型，协议验证不代表视觉判断可靠。

## 验收结果

- 全套311项通过，较B1新增38项；测试阻断网络连接。
- python compileall通过；git diff --check通过。
- 日志：[B_REMAINING_TEST_RESULTS.txt](B_REMAINING_TEST_RESULTS.txt)。
- 未调用API，未运行真实样本、基线或已有图片模型复判；原两次真实运行目录不改写。
- 合成用例覆盖不同主体、非法动作替换、嵌套参数、实际前后关系、失败/未验证状态、换底图、最近重采样、质量未知/错误/缓存/额度与任务冲突。

## 收尾边界与后续

B计划项机制可以收尾，但视觉有效性尚未验收。旧仅有rounds的历史记录语义不完整，兼容启发式不能还原真实动作前后收益；新运行使用transitions。

请先查看[AB_SUMMARY.md](AB_SUMMARY.md)了解累计改进与效果边界，再看[总方案](IMPROVEMENT_PLAN_SNAPSHOT.md)。推荐下一阶段C1/N10，先离线修正评测分母、最终引用、每任务效率。真实测试仍需单独安排一次、一个样本；不自动启用质量请求或增加基线运行。
