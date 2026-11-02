# 第二轮完整管线单次单样本测试

日期：2026-11-02。样本ge2_0616，仅运行一次，无基线、无追加重跑、无付费复判。本次未修改生产代码。

## 结果

成功完成解析、初始生图及首次验证；验证响应内部矛盾触发observation_invalid，未进入agent决策/编辑循环，未通过最终验收。不是parse_failed，也不是预算用尽。

| 项目 | 结果 |
|---|---|
| 命令 | `.venv\Scripts\python.exe -m tools.oneprompt loop round2_full_ge2_0616` |
| 运行目录 | outputs/runs/20261102-172315_round2_full_ge2_0616 |
| 解析 | 3个实体、10条约束，四路响应已保存；未出现名称冲突 |
| 图像调用 | 1次初始生成，0次编辑，预算上限8但未用完 |
| LLM调用 | 5次：4次解析、1次验证；无agent决策调用 |
| Token | 输入13125，输出3092，记账完整 |
| 记账耗时 | 119.86秒；解析约15.75秒、生图约23.05秒、验证约81.06秒 |
| 轮次/转换 | 1轮初始图，0次动作转换 |
| 最终选择 | round_0，accepted=false |
| errors字段 | 空；协议错误记在c10.issues及observation_protocol_failed事件中 |

## 查看图片

[本次初始图](../../outputs/runs/20261102-172315_round2_full_ge2_0616/images/ge2_0616_r0.jpeg)

[原始轨迹](../../outputs/runs/20261102-172315_round2_full_ge2_0616/trajectories/ge2_0616.json)

以下为助手直接查看已保存图片后的观察，不是额外API判定，也不是正式人工标注：能辨认出3个火烈鸟头颈和对应躯干、1匹马、4把椅子；马及鸟头部朝左，鸟位于马右侧，存在追随布局线索。肢体重叠区域仍应人工检查，不能据本次运行宣称形态问题已解决。

## 具体问题及位置

### 1. 实体枚举仍会编出多余实例（优先）

判官c1报告4只火烈鸟，列出4个不同bbox，全部标记distinct；图片中助手能辨认的是3只。完整枚举协议通过，不代表枚举对应真实独立个体；IoU重复框校验无法发现一个真实主体被拆成多个略有偏移的框。

位置：src/verifier/grounding.py、src/verifier/observation.py及src/skills/verify/judge/references/count.md。

下一步建议：离线检查本次4个框如何对应3个可见主体；完善独立主体证据和重叠/遮挡不确定性表达，不能只靠增加字段或要求“数准确”。不添加当前物种专用规则、不直接把目标数量当观察值、不通过固定扣1纠正。

### 2. 动作事实、检查结论与位置互相冲突（本次停止的直接原因）

c10报告facts：双方方向right、subject_relative_position=behind、subject_pose=active；但relation检查为contradicted，并要求加速、空间压缩趋势等额外线索。现有action.md已经明确这些时间推断不是单图必要条件。

src/verifier/grounding.py::_pursuit_issues按facts推导出relation应为supported，与模型contradicted冲突，返回pursuit_fact_check_conflict。src/verifier/observation.py将该观察标记invalid/uncertain；src/agent/harness.py::_run_agent_loop通过protocol_blocked停止，stop_reason=observation_invalid。

此外，所报subject框中心在object右侧；若双方真向右，则subject沿旅行方向应在前方，与behind冲突。当前校验先返回fact/check冲突，因而没有同时报告后续geometry冲突。这一项是对已保存响应的离线分析，不是轨迹中已有的第二条issue。

下一步建议：将事实与最终检查的职责分开，枚举多个独立错误以便定位；保留“不可信证据不能直接驱动编辑”的限制。明确可见方向、沿旅行方向的先后关系以及unclear处理，不依赖模型自由发挥额外动作标准。不能直接把程序推导出的supported当作图像事实正确的证明。

### 3. 协议失败保护有效，但目前整条修复链直接停止

保护逻辑避免了依据矛盾观察继续消耗编辑额度；也意味着本次并未验证agent能否修正实体或避免背景无效编辑。不能以判官9/10项satisfied宣称图片已满足9项：其中数量至少存在明显识别疑点。

位置：src/agent/harness.py、src/verifier/observation.py及最终结果报告。

下一步建议：先离线回放该响应，区分可确定的结构归一化与真实视觉未知；明确协议失败的有限恢复/停止策略和成本上限，不能直接放行或隐式增加付费复判。本次不实施恢复，也不重跑。

## 下一阶段推荐及测试目标

优先处理判官的实例真实性、方向/动作事实一致性与协议失败处理，R07实体别名继续保留但不应成为唯一重点。本次解析已通过，不能说明其所有变体兼容性已解决。

先用当前保存响应做不联网回放：错误必须定位到c10及具体冲突；拆分主体、重复枚举等问题不能仅凭格式完整判真；不可信事实不得自动提升为SAT或触发生图。随后再另行决定是否进行一次单样本真实验证。本次不足以评价编辑收益，也不足以比较agent与单次生成/best-of-n。
